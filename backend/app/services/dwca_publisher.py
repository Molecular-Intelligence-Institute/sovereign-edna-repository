import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from typing import Any
from xml.sax.saxutils import escape
import zipfile

from app.models import Community, CommunityPolicy, Dataset, Detection, Sample
from app.services.policy_engine import apply_spatial_precision


OCCURRENCE_COLUMNS = [
    "occurrenceID",
    "eventID",
    "materialSampleID",
    "basisOfRecord",
    "occurrenceStatus",
    "scientificName",
    "vernacularName",
    "taxonRank",
    "kingdom",
    "phylum",
    "class",
    "order",
    "family",
    "genus",
    "organismQuantity",
    "organismQuantityType",
    "eventDate",
    "decimalLatitude",
    "decimalLongitude",
    "geodeticDatum",
    "coordinateUncertaintyInMeters",
    "locality",
    "habitat",
    "samplingProtocol",
    "datasetName",
    "rightsHolder",
    "institutionCode",
    "ownerInstitutionCode",
    "informationWithheld",
    "dataGeneralizations",
    "dynamicProperties",
]

DNA_EXTENSION_COLUMNS = [
    "occurrenceID",
    "DNA_sequence",
    "target_gene",
    "pcr_primer_forward",
    "pcr_primer_reverse",
    "env_broad_scale",
    "env_local_scale",
    "env_medium",
    "samp_vol_we_dna_ext",
    "otu_class_appr",
    "sop",
]


def _coarsen_date_if_needed(date_str: str, coarsen_to_month: bool) -> str:
    if not coarsen_to_month or not date_str:
        return date_str
    return date_str[:7] if len(date_str) >= 7 else date_str


def build_darwin_core_archive(
    *,
    community: Community,
    dataset: Dataset,
    samples: list[Sample],
    detections: list[Detection],
    policy: CommunityPolicy,
    target_portal: str,  # "OBIS" | "GBIF" | "OBIS_AND_GBIF"
    ledger_preview_ref: str = "pending-gate3-ledger-seal",
) -> dict[str, Any]:
    """
    Generates a Darwin Core Archive (.zip) with Occurrence core + GBIF/OBIS DNADerivedData
    extension + EML v2.2.0 metadata + meta.xml, applying all tier-based policy transforms
    and embedding Local Contexts TK/BC Labels + Indigenous Metadata Bundle per the 2025
    GBIF Indigenous Data Governance Task Group pilots.
    """
    doc = policy.policy_json
    dataset_tier = dataset.default_consent_tier
    tier_rule = doc.get("tiers", {}).get(dataset_tier)
    if not tier_rule or not tier_rule.get("allow_obis_gbif_publish", False):
        raise PermissionError(f"Policy tier '{dataset_tier}' forbids OBIS/GBIF export.")

    transform = tier_rule.get("export_transform", {})
    strip_sample_ids = bool(transform.get("strip_sample_ids", False))
    aggregate_to_taxon = bool(transform.get("aggregate_to_taxon_occurrence", False))
    include_dna_sequence = bool(transform.get("include_dna_sequence", False))
    coarsen_dates = bool(transform.get("coarsen_dates_to_month", False))

    cs_rules = doc.get("culturally_sensitive_rules", {})
    exclude_cs = bool(cs_rules.get("exclude_from_obis_gbif", True))

    privacy_rules = doc.get("privacy_guard_rules", {})
    block_human_dna = bool(privacy_rules.get("block_human_dna_export", True))
    redact_haplotypes = bool(privacy_rules.get("redact_population_level_haplotypes", True))
    haplotype_withheld_stmt = str(
        privacy_rules.get(
            "haplotype_withheld_statement",
            "Population-level haplotype sequence redacted externally to prevent local genetic variation disclosure.",
        )
    )

    sample_by_id = {s.id: s for s in samples}
    excluded_sensitive_count = 0
    excluded_human_dna_count = 0
    redacted_haplotype_count = 0
    eligible_pairs: list[tuple[Sample, Detection, dict[str, Any]]] = []

    for det in detections:
        samp = sample_by_id.get(det.sample_id)
        if samp is None:
            continue
        if block_human_dna and (
            getattr(det, "human_dna_detected", False)
            or (det.scientific_name or "").strip().lower() == "homo sapiens"
        ):
            excluded_human_dna_count += 1
            continue
        effective_samp_tier = samp.consent_tier_override or dataset_tier
        samp_tier_rule = doc.get("tiers", {}).get(effective_samp_tier, {})
        if not samp_tier_rule.get("allow_obis_gbif_publish", False):
            excluded_sensitive_count += 1
            continue
        if (samp.culturally_sensitive or det.culturally_significant_species) and exclude_cs:
            excluded_sensitive_count += 1
            continue
        spatial = apply_spatial_precision(
            sample=samp,
            community=community,
            dataset=dataset,
            policy_json=doc,
            context="external",
        )
        eligible_pairs.append((samp, det, spatial))

    label_codes = [lbl.get("code", "") for lbl in (dataset.tk_bc_labels or []) if lbl.get("code")]
    dynamic_props_obj = {
        "indigenousGovernance": {
            "governingCommunity": community.name,
            "sovereigntyLabel": dataset.sovereignty_label,
            "sovereigntyFrameworks": ["CARE", "OCAP", "D4I-TDR"],
            "localContextsProjectId": community.local_contexts_project_id,
            "localContextsHubUrl": community.local_contexts_hub_url,
            "tkBcLabels": label_codes,
            "indigenousMetadataBundle": dataset.indigenous_metadata_bundle,
            "policyVersion": f"v{policy.version}",
            "targetPortal": target_portal,
            "ledgerReference": ledger_preview_ref,
        }
    }
    dynamic_props_str = json.dumps(dynamic_props_obj, sort_keys=True, separators=(",", ":"))

    occurrence_rows: list[dict[str, Any]] = []
    dna_rows: list[dict[str, Any]] = []
    applied_precisions: set[str] = set()
    proj_meta = dataset.faire_project_metadata or {}

    if aggregate_to_taxon:
        grouped: dict[tuple[Any, ...], dict[str, Any]] = {}
        for samp, det, spatial in eligible_pairs:
            applied_precisions.add(spatial["applied_precision"])
            c_date = _coarsen_date_if_needed(samp.event_date, coarsen_dates)
            group_key = (
                det.scientific_name,
                det.target_gene,
                c_date,
                spatial["decimalLatitude"],
                spatial["decimalLongitude"],
                spatial["applied_precision"],
            )
            if group_key not in grouped:
                occ_hash = hashlib.sha256(
                    f"{dataset.project_id}:{det.scientific_name}:{c_date}:{spatial['decimalLatitude']}:{spatial['decimalLongitude']}".encode(
                        "utf-8"
                    )
                ).hexdigest()[:16]
                occ_id = f"urn:sovereign-edna:{community.slug}:{dataset.project_id}:agg:{occ_hash}"
                grouped[group_key] = {
                    "occ_id": occ_id,
                    "samp": samp,
                    "det": det,
                    "spatial": spatial,
                    "event_date": c_date,
                    "total_reads": 0,
                    "sample_count": 0,
                    "has_sensitive_haplotype": False,
                }
            grouped[group_key]["total_reads"] += det.read_count
            grouped[group_key]["sample_count"] += 1
            if redact_haplotypes and getattr(det, "population_genetics_sensitive", False):
                grouped[group_key]["has_sensitive_haplotype"] = True
                redacted_haplotype_count += 1

        for grp in grouped.values():
            samp = grp["samp"]
            det = grp["det"]
            spatial = grp["spatial"]
            occ_id = grp["occ_id"]
            info_withheld = spatial["informationWithheld"]
            if grp["has_sensitive_haplotype"] and haplotype_withheld_stmt not in info_withheld:
                info_withheld = f"{info_withheld} {haplotype_withheld_stmt}".strip()
            gen_msg = (
                f"Aggregated across {grp['sample_count']} sample(s) to taxon occurrence; individual sample IDs and raw ASV sequences stripped. "
                + (spatial["dataGeneralizations"] or "")
            ).strip()
            occurrence_rows.append(
                {
                    "occurrenceID": occ_id,
                    "eventID": f"{dataset.project_id}-aggregated",
                    "materialSampleID": "",
                    "basisOfRecord": "MaterialSample",
                    "occurrenceStatus": "present",
                    "scientificName": det.scientific_name,
                    "vernacularName": det.vernacular_name,
                    "taxonRank": det.taxon_rank,
                    "kingdom": det.kingdom,
                    "phylum": det.phylum,
                    "class": det.class_name,
                    "order": det.order_name,
                    "family": det.family,
                    "genus": det.genus,
                    "organismQuantity": grp["total_reads"],
                    "organismQuantityType": "DNA sequence reads (aggregated)",
                    "eventDate": grp["event_date"],
                    "decimalLatitude": "" if spatial["decimalLatitude"] is None else spatial["decimalLatitude"],
                    "decimalLongitude": "" if spatial["decimalLongitude"] is None else spatial["decimalLongitude"],
                    "geodeticDatum": "WGS84",
                    "coordinateUncertaintyInMeters": ""
                    if spatial["coordinateUncertaintyInMeters"] is None
                    else spatial["coordinateUncertaintyInMeters"],
                    "locality": community.watershed_name or samp.geo_loc_name,
                    "habitat": samp.habitat,
                    "samplingProtocol": samp.samp_collect_device,
                    "datasetName": dataset.title,
                    "rightsHolder": community.name,
                    "institutionCode": community.slug.upper(),
                    "ownerInstitutionCode": community.name,
                    "informationWithheld": info_withheld,
                    "dataGeneralizations": gen_msg,
                    "dynamicProperties": dynamic_props_str,
                }
            )
            dna_rows.append(
                {
                    "occurrenceID": occ_id,
                    "DNA_sequence": "",
                    "target_gene": det.target_gene,
                    "pcr_primer_forward": det.pcr_primer_forward or proj_meta.get("pcr_primer_forward", ""),
                    "pcr_primer_reverse": det.pcr_primer_reverse or proj_meta.get("pcr_primer_reverse", ""),
                    "env_broad_scale": samp.env_broad_scale,
                    "env_local_scale": samp.env_local_scale,
                    "env_medium": samp.env_medium,
                    "samp_vol_we_dna_ext": "",
                    "otu_class_appr": proj_meta.get("otu_class_appr", "DADA2 ASV"),
                    "sop": proj_meta.get("sop", "FAIRe eDNA Metabarcoding SOP"),
                }
            )
    else:
        for samp, det, spatial in eligible_pairs:
            applied_precisions.add(spatial["applied_precision"])
            c_date = _coarsen_date_if_needed(samp.event_date, coarsen_dates)
            occ_id = f"urn:sovereign-edna:{community.slug}:{dataset.project_id}:{samp.samp_name}:{det.asv_id}"
            if strip_sample_ids:
                anon_ev = hashlib.sha256(f"{dataset.project_id}:{samp.samp_name}".encode("utf-8")).hexdigest()[:12]
                occ_id = f"urn:sovereign-edna:{community.slug}:{dataset.project_id}:{anon_ev}:{det.asv_id}"
                event_id = f"ev-{anon_ev}"
                mat_id = ""
            else:
                event_id = samp.samp_name
                mat_id = samp.samp_name

            seq_out = det.dna_sequence if include_dna_sequence else ""
            if samp.culturally_sensitive and cs_rules.get("redact_asv_sequence_externally", True):
                seq_out = ""

            info_withheld = spatial["informationWithheld"]
            if redact_haplotypes and getattr(det, "population_genetics_sensitive", False):
                seq_out = ""
                redacted_haplotype_count += 1
                if haplotype_withheld_stmt not in info_withheld:
                    info_withheld = f"{info_withheld} {haplotype_withheld_stmt}".strip()

            occurrence_rows.append(
                {
                    "occurrenceID": occ_id,
                    "eventID": event_id,
                    "materialSampleID": mat_id,
                    "basisOfRecord": "MaterialSample",
                    "occurrenceStatus": "present",
                    "scientificName": det.scientific_name,
                    "vernacularName": det.vernacular_name,
                    "taxonRank": det.taxon_rank,
                    "kingdom": det.kingdom,
                    "phylum": det.phylum,
                    "class": det.class_name,
                    "order": det.order_name,
                    "family": det.family,
                    "genus": det.genus,
                    "organismQuantity": det.read_count,
                    "organismQuantityType": "DNA sequence reads",
                    "eventDate": c_date,
                    "decimalLatitude": "" if spatial["decimalLatitude"] is None else spatial["decimalLatitude"],
                    "decimalLongitude": "" if spatial["decimalLongitude"] is None else spatial["decimalLongitude"],
                    "geodeticDatum": "WGS84",
                    "coordinateUncertaintyInMeters": ""
                    if spatial["coordinateUncertaintyInMeters"] is None
                    else spatial["coordinateUncertaintyInMeters"],
                    "locality": samp.geo_loc_name,
                    "habitat": samp.habitat,
                    "samplingProtocol": samp.samp_collect_device,
                    "datasetName": dataset.title,
                    "rightsHolder": community.name,
                    "institutionCode": community.slug.upper(),
                    "ownerInstitutionCode": community.name,
                    "informationWithheld": info_withheld,
                    "dataGeneralizations": spatial["dataGeneralizations"],
                    "dynamicProperties": dynamic_props_str,
                }
            )
            dna_rows.append(
                {
                    "occurrenceID": occ_id,
                    "DNA_sequence": seq_out,
                    "target_gene": det.target_gene,
                    "pcr_primer_forward": det.pcr_primer_forward or proj_meta.get("pcr_primer_forward", ""),
                    "pcr_primer_reverse": det.pcr_primer_reverse or proj_meta.get("pcr_primer_reverse", ""),
                    "env_broad_scale": samp.env_broad_scale,
                    "env_local_scale": samp.env_local_scale,
                    "env_medium": samp.env_medium,
                    "samp_vol_we_dna_ext": samp.water_volume_filtered_ml,
                    "otu_class_appr": proj_meta.get("otu_class_appr", "DADA2 ASV"),
                    "sop": proj_meta.get("sop", "FAIRe eDNA Metabarcoding SOP"),
                }
            )

    occ_tsv = _rows_to_tsv(OCCURRENCE_COLUMNS, occurrence_rows)
    dna_tsv = _rows_to_tsv(DNA_EXTENSION_COLUMNS, dna_rows)
    meta_xml = _build_meta_xml()
    eml_xml = _build_eml_xml(community=community, dataset=dataset, policy_version=policy.version, target_portal=target_portal)

    zip_buf = io.BytesIO()
    # Deterministic Zip timestamps so identical inputs yield reproducible SHA-256 hashes when needed
    fixed_dt = (2026, 11, 11, 12, 0, 0)
    for fname, body in [
        ("occurrence.txt", occ_tsv.encode("utf-8")),
        ("dna_derived_data.txt", dna_tsv.encode("utf-8")),
        ("meta.xml", meta_xml.encode("utf-8")),
        ("eml.xml", eml_xml.encode("utf-8")),
    ]:
        with zipfile.ZipFile(zip_buf, mode="a", compression=zipfile.ZIP_DEFLATED) as zf:
            zi = zipfile.ZipInfo(filename=fname, date_time=fixed_dt)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(zi, body)

    archive_bytes = zip_buf.getvalue()
    payload_sha256 = hashlib.sha256(archive_bytes).hexdigest()
    summary_precision = sorted(applied_precisions)[0] if applied_precisions else "withheld"

    return {
        "archive_bytes": archive_bytes,
        "payload_sha256": payload_sha256,
        "exported_record_count": len(occurrence_rows),
        "excluded_sensitive_count": excluded_sensitive_count,
        "excluded_human_dna_count": excluded_human_dna_count,
        "redacted_haplotype_count": redacted_haplotype_count,
        "exported_occurrence_ids": [r["occurrenceID"] for r in occurrence_rows],
        "applied_tier": dataset_tier,
        "applied_precision": summary_precision,
        "occurrence_preview": occurrence_rows[:5],
        "dna_extension_preview": dna_rows[:5],
        "eml_xml": eml_xml,
    }


def _rows_to_tsv(columns: list[str], rows: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=columns, delimiter="\t", lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: r.get(k, "") for k in columns})
    return buf.getvalue()


def _build_meta_xml() -> str:
    occ_fields = "\n".join(
        f'    <field index="{idx}" term="http://rs.tdwg.org/dwc/terms/{col}"/>'
        for idx, col in enumerate(OCCURRENCE_COLUMNS)
    )
    dna_term_ns = {
        "occurrenceID": "http://rs.tdwg.org/dwc/terms/occurrenceID",
        "DNA_sequence": "http://rs.gbif.org/terms/1.0/DNA_sequence",
        "target_gene": "http://rs.gbif.org/terms/1.0/target_gene",
        "pcr_primer_forward": "http://rs.gbif.org/terms/1.0/pcr_primer_forward",
        "pcr_primer_reverse": "http://rs.gbif.org/terms/1.0/pcr_primer_reverse",
        "env_broad_scale": "http://rs.gbif.org/terms/1.0/env_broad_scale",
        "env_local_scale": "http://rs.gbif.org/terms/1.0/env_local_scale",
        "env_medium": "http://rs.gbif.org/terms/1.0/env_medium",
        "samp_vol_we_dna_ext": "http://rs.gbif.org/terms/1.0/samp_vol_we_dna_ext",
        "otu_class_appr": "http://rs.gbif.org/terms/1.0/otu_class_appr",
        "sop": "http://rs.gbif.org/terms/1.0/sop",
    }
    dna_fields = "\n".join(
        f'    <field index="{idx}" term="{dna_term_ns[col]}"/>'
        for idx, col in enumerate(DNA_EXTENSION_COLUMNS)
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<archive xmlns="http://rs.tdwg.org/dwc/text/" metadata="eml.xml">
  <core encoding="UTF-8" fieldsTerminatedBy="\\t" linesTerminatedBy="\\n" ignoreHeaderLines="1" rowType="http://rs.tdwg.org/dwc/terms/Occurrence">
    <files>
      <location>occurrence.txt</location>
    </files>
    <id index="0" />
{occ_fields}
  </core>
  <extension encoding="UTF-8" fieldsTerminatedBy="\\t" linesTerminatedBy="\\n" ignoreHeaderLines="1" rowType="http://rs.gbif.org/terms/1.0/DNADerivedData">
    <files>
      <location>dna_derived_data.txt</location>
    </files>
    <coreid index="0" />
{dna_fields}
  </extension>
</archive>
"""


def _build_eml_xml(*, community: Community, dataset: Dataset, policy_version: int, target_portal: str) -> str:
    pub_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    labels_xml_parts: list[str] = []
    rights_label_lines: list[str] = []
    for lbl in dataset.tk_bc_labels or []:
        code = escape(str(lbl.get("code", "")))
        name = escape(str(lbl.get("name", "")))
        ltype = escape(str(lbl.get("label_type", "BC")))
        uri = escape(str(lbl.get("hub_uri", "")))
        txt = escape(str(lbl.get("community_text", "")))
        labels_xml_parts.append(
            f'          <label code="{code}" type="{ltype}" uri="{uri}"><name>{name}</name><communityText>{txt}</communityText></label>'
        )
        rights_label_lines.append(f"[{code}] {name}: {txt}")

    labels_block = "\n".join(labels_xml_parts)
    labels_prose = " | ".join(rights_label_lines)
    imb = dataset.indigenous_metadata_bundle or {}
    authority = escape(str(imb.get("governing_authority", community.name)))
    fpic_id = escape(str(imb.get("fpic_agreement_id", "stored-in-tdr")))

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<eml:eml xmlns:eml="https://eml.ecoinformatics.org/eml-2.2.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         packageId="urn:sovereign-edna:{escape(community.slug)}:{escape(dataset.project_id)}:v{policy_version}"
         system="sovereign-edna-tdr">
  <dataset>
    <title>{escape(dataset.title)}</title>
    <creator>
      <organizationName>{escape(community.name)}</organizationName>
      <electronicMailAddress>{escape(community.custodian_contact)}</electronicMailAddress>
    </creator>
    <pubDate>{pub_date}</pubDate>
    <abstract>
      <para>{escape(dataset.plain_summary)}</para>
    </abstract>
    <intellectualRights>
      <para>Sovereignty Notice ({escape(dataset.sovereignty_label)}): Governed by {escape(community.name)} under CARE and OCAP Principles. Released via Gate 3 community decision for {escape(target_portal)}. Local Contexts Labels: {labels_prose}</para>
    </intellectualRights>
    <associatedParty>
      <organizationName>{escape(community.name)}</organizationName>
      <role>rightsHolder</role>
    </associatedParty>
  </dataset>
  <additionalMetadata>
    <metadata>
      <indigenousGovernance standard="IndigenousMetadataBundle-2023+GBIF-IDG-Pilot-2025">
        <governingAuthority>{authority}</governingAuthority>
        <fpicAgreementReference>{fpic_id}</fpicAgreementReference>
        <localContextsProject id="{escape(community.local_contexts_project_id)}" url="{escape(community.local_contexts_hub_url)}">
{labels_block}
        </localContextsProject>
      </indigenousGovernance>
    </metadata>
  </additionalMetadata>
</eml:eml>
"""
