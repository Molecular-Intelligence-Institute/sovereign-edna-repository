from datetime import datetime, timedelta, timezone
import json
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Agreement,
    BenefitSharingObligation,
    Community,
    CommunityPolicy,
    CulturalCertification,
    Dataset,
    Detection,
    GateReviewRecord,
    GovernanceBody,
    PublishedRelease,
    ReconsentEvent,
    ReferenceLibrary,
    ReferenceSequence,
    ResearchProductRequest,
    ResearchRequest,
    Sample,
    SecuredWorkspace,
    TerritoryCoConsent,
    UserAccount,
)
from app.services.dwca_publisher import build_darwin_core_archive
from app.services.faire_ingest import build_fairesheets_xlsx, validate_faire_payload
from app.services.harmonization import harmonize_dataset_into_zone
from app.services.ledger import append_ledger_entry
from app.services.policy_engine import get_seed_policy_copy
from app.services.storage import ObjectStore, sync_encrypted_community_backup


LOCAL_CONTEXTS_CATALOG = [
    {
        "code": "BC_P",
        "label_type": "BC",
        "name": "BC Provenance (BC P)",
        "hub_uri": "https://localcontextshub.org/labels/bc-provenance/",
        "community_text": "This environmental DNA dataset originates from ancestral waters stewarded by the Tidelands Salmon & Creek Stewardship Council (Fictional Demo Nation).",
    },
    {
        "code": "BC_CV",
        "label_type": "BC",
        "name": "BC Consent Verified (BC CV)",
        "hub_uri": "https://localcontextshub.org/labels/bc-consent-verified/",
        "community_text": "Free, Prior, and Informed Consent and Tribal governance protocols are verified and recorded in the Tribal Data Repository.",
    },
    {
        "code": "BC_RU",
        "label_type": "BC",
        "name": "BC Research Use (BC RU)",
        "hub_uri": "https://localcontextshub.org/labels/bc-research-use/",
        "community_text": "Permitted for non-extractive ecological research subject to Gate 1–3 review, workspace confinement, and mandatory reporting back to the community.",
    },
    {
        "code": "TK_A",
        "label_type": "TK",
        "name": "TK Attribution (TK A)",
        "hub_uri": "https://localcontextshub.org/labels/tk-attribution/",
        "community_text": "Every derived figure, report, or biodiversity record must explicitly attribute the governing community as Rights Holder.",
    },
    {
        "code": "TK_CS",
        "label_type": "TK",
        "name": "TK Culturally Sensitive (TK CS)",
        "hub_uri": "https://localcontextshub.org/labels/tk-culturally-sensitive/",
        "community_text": "Includes sampling sites or culturally significant species requiring spatial withholding and exclusion from public aggregators.",
    },
    {
        "code": "TK_NC",
        "label_type": "TK",
        "name": "TK Non-Commercial (TK NC)",
        "hub_uri": "https://localcontextshub.org/labels/tk-non-commercial/",
        "community_text": "Commercial bioprospecting, patenting, or monetization of sequences and ecological metadata is prohibited.",
    },
]


FRESHWATER_TAXA = [
    ("ASV_12S_001", "Oncorhynchus tshawytscha", "Chinook salmon", "Actinopteri", "Salmoniformes", "Salmonidae", "Oncorhynchus", "CTAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCAAGTTGAT", True),
    ("ASV_12S_002", "Oncorhynchus kisutch", "Coho salmon", "Actinopteri", "Salmoniformes", "Salmonidae", "Oncorhynchus", "CTAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCTCAAGTTGAC", True),
    ("ASV_12S_003", "Oncorhynchus mykiss", "Steelhead / Rainbow trout", "Actinopteri", "Salmoniformes", "Salmonidae", "Oncorhynchus", "CTAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCAAGCTGAT", False),
    ("ASV_12S_004", "Salvelinus confluentus", "Bull trout", "Actinopteri", "Salmoniformes", "Salmonidae", "Salvelinus", "CTAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGACCCAAGTTGAT", False),
    ("ASV_12S_005", "Entosphenus tridentatus", "Pacific lamprey", "Hyperoartia", "Petromyzontiformes", "Petromyzontidae", "Entosphenus", "CACGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCTAGTTGAA", True),
    ("ASV_12S_006", "Cottus rhotheus", "Torrent sculpin", "Actinopteri", "Scorpaeniformes", "Cottidae", "Cottus", "CGAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCAAGTTGTT", False),
    ("ASV_12S_007", "Prosopium williamsoni", "Mountain whitefish", "Actinopteri", "Salmoniformes", "Salmonidae", "Prosopium", "CTAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCAAGTGGAT", False),
    ("ASV_12S_008", "Dicamptodon tenebrosus", "Coastal giant salamander", "Amphibia", "Caudata", "Dicamptodontidae", "Dicamptodon", "CAAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCTCAAGTTGAA", False),
]

ESTUARY_TAXA = [
    ("ASV_COI_101", "Thaleichthys pacificus", "Eulachon (Candlefish)", "Actinopteri", "Osmeriformes", "Osmeridae", "Thaleichthys", "TCTCAACCAACCACAAAGACATTGGCACCCTCTATCTTGTATTTGGTGCCTGAGCCG", True),
    ("ASV_COI_102", "Hypomesus pretiosus", "Surf smelt", "Actinopteri", "Osmeriformes", "Osmeridae", "Hypomesus", "TCTCAACCAACCACAAAGACATTGGCACCCTGTATCTTGTATTTGGTGCCTGAGCTG", False),
    ("ASV_COI_103", "Clupea pallasii", "Pacific herring", "Actinopteri", "Clupeiformes", "Clupeidae", "Clupea", "CCTCAACCAACCACAAAGACATTGGCACCCTCTACCTTGTATTTGGTGCCTGAGCCG", False),
    ("ASV_COI_104", "Metacarcinus magister", "Dungeness crab", "Malacostraca", "Decapoda", "Cancridae", "Metacarcinus", "GCTCAACCAACCACAAAGACATTGGTACTCTTTATTTTGTATTTGGTGCATGAGCTG", False),
    ("ASV_COI_105", "Ostrea lurida", "Olympia oyster", "Bivalvia", "Ostreida", "Ostreidae", "Ostrea", "ACTCAACCAACCACAAAGACATTGGGACTCTTTATCTTGTATTCGGTGCCTGAGCCG", False),
    ("ASV_COI_106", "Pholis laeta", "Crescent gunnel", "Actinopteri", "Perciformes", "Pholidae", "Pholis", "TCTCAACCAACCACAAAGACATTGGCACCCTTTATCTCGTATTTGGTGCCTGAGCCG", False),
    ("ASV_COI_107", "Cymatogaster aggregata", "Shiner perch", "Actinopteri", "Ovalentaria", "Embiotocidae", "Cymatogaster", "TCTCAACCAACCACAAAGACATTGGCACTCTCTATCTTGTATTTGGTGCCTGAGCCG", False),
    ("ASV_COI_108", "Platichthys stellatus", "Starry flounder", "Actinopteri", "Pleuronectiformes", "Pleuronectidae", "Platichthys", "TCTCAACCAACCACAAAGACATTGGCACCCTCTATCTTGTATTCGGTGCCTGAGCTG", False),
]


def seed_if_empty(db: Session) -> bool:
    existing = db.scalar(select(Community).limit(1))
    if existing is not None:
        return False

    store = ObjectStore()

    # 1. Seed Fictional Governing Community
    comm = Community(
        id="comm-tcsc-fictional",
        slug="tidelands-creek-demo",
        name="Tidelands Salmon & Creek Stewardship Council (Fictional Demo Community)",
        is_fictional_seed=True,
        territory_description=(
            "Fictional coastal-watershed Tribal community created solely as an un-adopted co-design "
            "reference example. Spans an upper snowmelt salmonid river basin and tidal eelgrass estuary."
        ),
        watershed_name="Cedar-Fall River & Tidelands Reach (Fictional Basin)",
        watershed_centroid_lat=47.082,
        watershed_centroid_lon=-122.715,
        participation_mode="research_with_conditions",
        harmonization_opt_in=True,
        federated_listing_enabled=True,
        local_contexts_project_id="lc-proj-fictional-tcsc-2026",
        local_contexts_hub_url="https://localcontextshub.org/projects/lc-proj-fictional-tcsc-2026",
        indigenous_authority_statement=(
            "All environmental DNA sequences and ecological context from Tidelands waters remain the "
            "sovereign property of the community under CARE and OCAP principles."
        ),
        custodian_contact="steward@tidelands-demo.example.org",
        governance_tier="local_hapori",
        interim_governance_active=False,
        interim_governance_body_code=None,
        overlapping_territory_community_ids=["comm-headwater-neighbor-fictional"],
    )
    db.add(comm)
    db.flush()

    # 2. Seed D4I Governance Bodies (2 voting committees, 2 advisory groups, coordinator, sovereign Nation)
    bodies = [
        GovernanceBody(
            code="program_coordinator",
            name="TDR Program Coordinators",
            body_type="coordinator",
            has_voting_privilege=False,
            description="Reviews Gate 1 Initial Research Requests (1-paragraph fit check) before inviting a Detailed Request.",
        ),
        GovernanceBody(
            code="data_access_and_use_committee",
            name="Data Access and Use Committee (DAUC)",
            body_type="voting_committee",
            has_voting_privilege=True,
            description="D4I voting committee reviewing Gate 2 Detailed Requests and Gate 3 Research Product Requests.",
        ),
        GovernanceBody(
            code="tribal_community_engagement_committee",
            name="Tribal Community Engagement Committee (TCEC)",
            body_type="voting_committee",
            has_voting_privilege=True,
            description="D4I voting committee evaluating community benefit-sharing, reciprocity, and engagement.",
        ),
        GovernanceBody(
            code="data_advisory_group",
            name="Data Advisory Group (DAG)",
            body_type="advisory_group",
            has_voting_privilege=False,
            description="Non-voting technical advisory body advising on eDNA bioinformatics, spatial privacy, and FAIRe standards.",
        ),
        GovernanceBody(
            code="tribal_advisory_group",
            name="Tribal Advisory Group (TAG)",
            body_type="advisory_group",
            has_voting_privilege=False,
            description="Non-voting cultural and sovereignty advisory body advising on traditional territories and sensitive species.",
        ),
        GovernanceBody(
            code="governing_tribal_nation",
            name="Tidelands Stewardship Council (Governing Tribal Nation Decision)",
            body_type="sovereign_authority",
            has_voting_privilege=True,
            community_id=comm.id,
            description="Holds final, binding decision authority at Gate 2, Gate 3, policy rules, OBIS/GBIF initiation, and revocation.",
        ),
        GovernanceBody(
            code="PAN_TRIBAL_ROPU",
            name="Pan-Tribal eDNA Oversight Rōpū (Federated Tier 2)",
            body_type="pan_tribal_oversight",
            has_voting_privilege=True,
            description=(
                "Tier 2 federated Indigenous oversight body coordinating cultural competency certification, "
                "pan-tribal decertification, and optional interim placeholder governance for communities building local capacity."
            ),
        ),
    ]
    db.add_all(bodies)

    # 3. Seed Users (matching Keycloak realm accounts 1:1)
    users = [
        UserAccount(
            id="usr-steward-nadia",
            username="steward_nadia",
            display_name="Nadia Tahoma (Data Steward)",
            email="nadia.steward@tidelands-demo.example.org",
            organization=comm.name,
            community_id=comm.id,
            roles=["data_steward", "tribal_decision_maker"],
        ),
        UserAccount(
            id="usr-elder-caleb",
            username="reviewer_caleb",
            display_name="CalebSqually (Tribal Reviewer & TAG Advisor)",
            email="caleb.council@tidelands-demo.example.org",
            organization=comm.name,
            community_id=comm.id,
            roles=["tribal_decision_maker", "tag_advisor"],
        ),
        UserAccount(
            id="usr-viewer-iris",
            username="viewer_iris",
            display_name="Iris Kitsap (Community Fisheries Biologist)",
            email="iris@tidelands-demo.example.org",
            organization=comm.name,
            community_id=comm.id,
            roles=["viewer"],
        ),
        UserAccount(
            id="usr-coord-jordan",
            username="coordinator_jordan",
            display_name="Jordan Reyes (TDR Program Coordinator)",
            email="jordan.coord@tdr-demo.example.org",
            organization="TDR Operations Office",
            roles=["program_coordinator"],
        ),
        UserAccount(
            id="usr-dauc-leilani",
            username="dauc_leilani",
            display_name="Dr. Leilani Kealoha (DAUC Voting Chair)",
            email="leilani.dauc@tdr-demo.example.org",
            organization="Data Access and Use Committee",
            roles=["dauc_member", "tcec_member", "dag_advisor"],
        ),
        UserAccount(
            id="usr-res-maya",
            username="researcher_maya",
            display_name="Dr. Maya Lin (Group A — Approved Researcher)",
            email="maya.lin@pacificwatershed.edu",
            organization="Pacific Watershed Genomics Lab",
            research_group="Group A",
            roles=["researcher"],
        ),
        UserAccount(
            id="usr-res-evan",
            username="researcher_evan",
            display_name="Dr. Evan Ross (Group A — Unapproved Colleague)",
            email="evan.ross@pacificwatershed.edu",
            organization="Pacific Watershed Genomics Lab",
            research_group="Group A",
            roles=["researcher"],
        ),
        UserAccount(
            id="usr-res-samira",
            username="researcher_samira",
            display_name="Dr. Samira Patel (Group B — Applicant)",
            email="samira.patel@coastalrestoration.org",
            organization="Coastal Restoration Institute",
            research_group="Group B",
            roles=["researcher"],
        ),
    ]
    db.add_all(users)

    # 4. Seed Version 1 Declarative Policy in Database
    policy = CommunityPolicy(
        id="pol-tcsc-v1",
        community_id=comm.id,
        version=1,
        is_active=True,
        policy_json=get_seed_policy_copy(),
        rationale="Initial placeholder community policy co-design baseline (4 tiers + D4I workspace confinement).",
        created_by="steward_nadia",
    )
    db.add(policy)
    db.flush()

    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="data_steward",
        action_type="POLICY_INITIALIZED",
        target_objects={"policy_id": policy.id, "version": 1},
        policy_version_id="v1",
        rationale="Initialized declarative consent tier policy in database.",
    )

    # 5. Seed the Three D4I Agreement Types as Stored Objects
    agr_upload_doc = {
        "agreement_type": "data_upload_and_storage",
        "governing_community": comm.name,
        "participation_mode": "research_with_conditions",
        "harmonization_opt_in": True,
        "ownership_clause": "The Community retains 100% sovereign ownership and jurisdiction over all raw and harmonized eDNA data.",
    }
    agr_upload_uri = store.put_bytes(
        ObjectStore.build_community_key(comm.slug, "agreements", "agr_upload_storage_2026.json"),
        json.dumps(agr_upload_doc, indent=2).encode("utf-8"),
        "application/json",
    )
    agr_upload = Agreement(
        id="agr-upload-001",
        community_id=comm.id,
        agreement_type="data_upload_and_storage",
        title="Tribal Data Upload, Sovereign Storage & Opt-In Harmonization Agreement",
        status="executed",
        counterparty_name="Sovereign eDNA TDR Host Infrastructure",
        terms_json=agr_upload_doc,
        storage_key=agr_upload_uri,
        signed_by_community="Nadia Tahoma, Data Steward",
        signed_by_counterparty="TDR Operations Lead",
    )

    agr_sec_doc = {
        "agreement_type": "interconnectivity_security",
        "partner_backup_protocol": "SFTP over Ed25519 SSH key + AES-256-GCM client-side envelope encryption",
        "federated_catalogue_opt_in": True,
        "raw_transfer_prohibited": True,
    }
    agr_sec_uri = store.put_bytes(
        ObjectStore.build_community_key(comm.slug, "agreements", "agr_interconnectivity_security_2026.json"),
        json.dumps(agr_sec_doc, indent=2).encode("utf-8"),
        "application/json",
    )
    agr_sec = Agreement(
        id="agr-security-001",
        community_id=comm.id,
        agreement_type="interconnectivity_security",
        title="Partner Encrypted Backup (SFTP+SSH) & Federated Summary Security Agreement",
        status="executed",
        counterparty_name="Partner University Enterprise Backup Node",
        terms_json=agr_sec_doc,
        storage_key=agr_sec_uri,
        signed_by_community="Nadia Tahoma, Data Steward",
        signed_by_counterparty="Partner CISO",
    )
    db.add_all([agr_upload, agr_sec])
    db.flush()

    # 6. Seed Dataset 1: Freshwater Stream (~22 samples, including 2 culturally sensitive restricted sites)
    ds1_proj = {
        "project_id": "TCSC-FW-2026-12S",
        "project_name": "Upper Cedar-Fall Creek Salmonid & Lamprey eDNA Survey",
        "project_contact": "Nadia Tahoma <steward@tidelands-demo.example.org>",
        "checkls_ver": "FAIRe-NOAA-v1.0.2",
        "assay_name": "MiFish-U-12S",
        "assay_type": "metabarcoding",
        "target_gene": "12S rRNA",
        "pcr_primer_forward": "GTCGGTAAAACTCGTGCCAGC",
        "pcr_primer_reverse": "CATAGTGGGGTATCTAATCCCAGTTTG",
        "sop": "https://doi.org/10.17504/protocols.io.faire-stream-12s",
        "otu_db": "NCBI MitoFish + Regional Voucher Reference v4",
        "otu_class_appr": "DADA2 exact ASV + LCA >= 0.97",
        "seq_meth": "Illumina MiSeq 2x150bp",
    }
    ds1_samples_raw = []
    ds1_detections_raw = []
    for idx in range(1, 23):
        sname = f"FW-S{idx:02d}"
        lat = round(47.110 + idx * 0.0085, 5)
        lon = round(-122.640 - idx * 0.0062, 5)
        is_sensitive = idx in (7, 18)
        loc_name = (
            "USA: Cedar-Fall Basin, Ancestral First-Salmon Weir Pool"
            if idx == 7
            else "USA: Cedar-Fall Basin, Ceremonial Falls Lamprey Refuge"
            if idx == 18
            else f"USA: Cedar-Fall Creek Reach {(idx - 1) // 4 + 1}"
        )
        habitat = "step-pool riffle" if idx % 2 == 1 else "off-channel rearing pool"
        ds1_samples_raw.append(
            {
                "samp_name": sname,
                "eventDate": f"2026-08-{(idx % 20) + 1:02d}",
                "decimalLatitude": lat,
                "decimalLongitude": lon,
                "geo_loc_name": loc_name,
                "habitat": habitat,
                "env_broad_scale": "freshwater river biome [ENVO:01000253]",
                "env_local_scale": "stream riffle [ENVO:00000148]",
                "env_medium": "river water [ENVO:00002011]",
                "samp_collect_device": "Smith-Root eDNA Backpack Sampler (0.45um PES)",
                "samp_vol_we_dna_ext": 1200.0,
                "informationWithheld": "Exact sacred site location withheld." if is_sensitive else "",
                "dataGeneralization": "" if not is_sensitive else "Generalized per TK Culturally Sensitive protocol.",
                "_culturally_sensitive": is_sensitive,
                "_sensitivity_note": (
                    "Adjacent to ancestral First-Salmon ceremony weir; coordinates never shared externally."
                    if idx == 7
                    else "Traditional Pacific lamprey harvest pool; protected by Elder council resolution."
                    if idx == 18
                    else ""
                ),
            }
        )
        # 3 taxa per sample
        chosen = [
            FRESHWATER_TAXA[idx % len(FRESHWATER_TAXA)],
            FRESHWATER_TAXA[(idx + 2) % len(FRESHWATER_TAXA)],
            FRESHWATER_TAXA[4 if is_sensitive else (idx + 5) % len(FRESHWATER_TAXA)],
        ]
        seen_asv = set()
        for t in chosen:
            if t[0] in seen_asv:
                continue
            seen_asv.add(t[0])
            ds1_detections_raw.append(
                {
                    "samp_name": sname,
                    "asv_id": t[0],
                    "scientific_name": t[1],
                    "vernacular_name": t[2],
                    "class_name": t[3],
                    "order_name": t[4],
                    "family": t[5],
                    "genus": t[6],
                    "read_count": 640 + (idx * 137) % 4200,
                    "confidence": round(0.96 + (idx % 4) * 0.01, 3),
                    "dna_sequence": t[7],
                    "culturally_significant_species": t[8],
                }
            )

    ds1_labels = [l for l in LOCAL_CONTEXTS_CATALOG if l["code"] in {"BC_P", "BC_CV", "BC_RU", "TK_A", "TK_CS", "TK_NC"}]
    ds1_imb = {
        "governing_authority": comm.name,
        "fpic_status": "Verified under Tribal Resolution #2026-04 (Fictional)",
        "fpic_agreement_id": agr_upload.id,
        "traditional_territory": "Upper Cedar-Fall Watershed",
        "custodian_contact": comm.custodian_contact,
    }
    ds1_val = validate_faire_payload(
        project_metadata=ds1_proj,
        samples=ds1_samples_raw,
        detections=ds1_detections_raw,
        indigenous_bundle=ds1_imb,
        tk_bc_labels=ds1_labels,
    )
    ds1_xlsx = build_fairesheets_xlsx(
        project_metadata=ds1_proj, samples=ds1_samples_raw, detections=ds1_detections_raw
    )
    ds1_raw_uri = store.put_bytes(
        ObjectStore.build_community_key(comm.slug, "raw", "TCSC-FW-2026-12S_FAIReSheets.xlsx"),
        ds1_xlsx,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    ds1 = Dataset(
        id="ds-freshwater-001",
        project_id="TCSC-FW-2026-12S",
        community_id=comm.id,
        title="Upper Cedar-Fall Creek Salmonid & Lamprey eDNA Survey",
        plain_summary=(
            "22 freshwater stream filter samples targeting salmon, trout, lamprey, and amphibians via 12S rRNA "
            "metabarcoding. Includes two culturally sensitive ceremonial/harvest pools with restricted locations."
        ),
        ecosystem_type="freshwater_stream",
        collection_summary="1.2 L surface creek water filtered on 0.45 µm PES membranes via backpack peristaltic pump; MiFish-U 12S amplicon sequencing.",
        default_consent_tier="request",
        sovereignty_label="Tribal Sovereign Data — CARE & OCAP Governed (Reviewed Workspace Access Only)",
        tk_bc_labels=ds1_labels,
        indigenous_metadata_bundle=ds1_imb,
        faire_project_metadata=ds1_proj,
        faire_field_names=ds1_val["present_faire_terms"],
        faire_validation_report=ds1_val,
        zone_state="raw_only",
        raw_storage_key=ds1_raw_uri,
        last_governance_note="Registered by Community Data Steward; 2 sacred creek sites restricted.",
    )
    db.add(ds1)
    db.flush()

    ds1_sample_map: dict[str, Sample] = {}
    for s in ds1_samples_raw:
        is_sens = bool(s["_culturally_sensitive"])
        samp_obj = Sample(
            dataset_id=ds1.id,
            samp_name=s["samp_name"],
            event_date=s["eventDate"],
            decimal_latitude=s["decimalLatitude"],
            decimal_longitude=s["decimalLongitude"],
            coordinate_uncertainty_in_meters=4.0,
            geo_loc_name=s["geo_loc_name"],
            habitat=s["habitat"],
            env_broad_scale=s["env_broad_scale"],
            env_local_scale=s["env_local_scale"],
            env_medium=s["env_medium"],
            samp_collect_device=s["samp_collect_device"],
            water_volume_filtered_ml=s["samp_vol_we_dna_ext"],
            target_gene="12S rRNA",
            sequencing_lab="Native Waters Molecular Lab (Tribal Facility)",
            information_withheld=s["informationWithheld"],
            data_generalization=s["dataGeneralization"],
            consent_tier_override="closed" if s["samp_name"] == "FW-S07" else None,
            location_precision_override="withheld" if is_sens else None,
            culturally_sensitive=is_sens,
            cultural_sensitivity_note=s["_sensitivity_note"],
        )
        db.add(samp_obj)
        ds1_sample_map[s["samp_name"]] = samp_obj
    db.flush()

    for d in ds1_detections_raw:
        db.add(
            Detection(
                sample_id=ds1_sample_map[d["samp_name"]].id,
                dataset_id=ds1.id,
                asv_id=d["asv_id"],
                scientific_name=d["scientific_name"],
                vernacular_name=d["vernacular_name"],
                class_name=d["class_name"],
                order_name=d["order_name"],
                family=d["family"],
                genus=d["genus"],
                read_count=d["read_count"],
                confidence=d["confidence"],
                assay_name="MiFish-U-12S",
                target_gene="12S rRNA",
                dna_sequence=d["dna_sequence"],
                pcr_primer_forward=ds1_proj["pcr_primer_forward"],
                pcr_primer_reverse=ds1_proj["pcr_primer_reverse"],
                culturally_significant_species=d["culturally_significant_species"],
            )
        )

    # 7. Seed Dataset 2: Estuary (~20 samples, open_with_attribution, plus 1 culturally sensitive clam garden site)
    ds2_proj = {
        "project_id": "TCSC-EST-2026-COI",
        "project_name": "Tidelands Eelgrass & Smelt Estuary eDNA Monitoring",
        "project_contact": "Nadia Tahoma <steward@tidelands-demo.example.org>",
        "checkls_ver": "FAIRe-NOAA-v1.0.2",
        "assay_name": "Leray-XT-COI",
        "assay_type": "metabarcoding",
        "target_gene": "COI",
        "pcr_primer_forward": "GGWACWGGWTGAACWGTWTAYCCYCC",
        "pcr_primer_reverse": "TAIACYTCIGGRTGICCRAARAAYCA",
        "sop": "https://doi.org/10.17504/protocols.io.faire-estuary-coi",
        "otu_db": "BOLD + WoRMS Estuarine Reference v2026",
        "otu_class_appr": "DADA2 ASV + Sintax >= 0.95",
        "seq_meth": "Illumina NextSeq 2000 2x300bp",
    }
    ds2_samples_raw = []
    ds2_detections_raw = []
    for idx in range(1, 21):
        sname = f"EST-S{idx:02d}"
        lat = round(47.040 + idx * 0.0055, 5)
        lon = round(-122.810 + idx * 0.0070, 5)
        is_sensitive = idx == 14
        loc_name = (
            "USA: Tidelands Reach, Ancestral Intertidal Clam Garden"
            if is_sensitive
            else f"USA: Tidelands Estuary Zone {(idx - 1) // 5 + 1}"
        )
        habitat = "eelgrass meadow (Zostera marina)" if idx % 2 == 0 else "tidal mudflat channel"
        ds2_samples_raw.append(
            {
                "samp_name": sname,
                "eventDate": f"2026-09-{(idx % 20) + 1:02d}",
                "decimalLatitude": lat,
                "decimalLongitude": lon,
                "geo_loc_name": loc_name,
                "habitat": habitat,
                "env_broad_scale": "estuarine biome [ENVO:01000020]",
                "env_local_scale": "eelgrass bed [ENVO:01000056]",
                "env_medium": "brackish water [ENVO:00002019]",
                "samp_collect_device": "Sterivex 0.22um enclosed capsule filter",
                "samp_vol_we_dna_ext": 1000.0,
                "informationWithheld": "Ancestral clam garden coordinates withheld." if is_sensitive else "",
                "dataGeneralization": "Generalized to 10 km grid on external release.",
                "_culturally_sensitive": is_sensitive,
                "_sensitivity_note": (
                    "Pre-contact rock-walled clam garden terrace; protected from recreational harvesting disturbance."
                    if is_sensitive
                    else ""
                ),
            }
        )
        chosen = [
            ESTUARY_TAXA[idx % len(ESTUARY_TAXA)],
            ESTUARY_TAXA[(idx + 3) % len(ESTUARY_TAXA)],
            ESTUARY_TAXA[(idx + 6) % len(ESTUARY_TAXA)],
        ]
        for t in chosen:
            ds2_detections_raw.append(
                {
                    "samp_name": sname,
                    "asv_id": t[0],
                    "scientific_name": t[1],
                    "vernacular_name": t[2],
                    "class_name": t[3],
                    "order_name": t[4],
                    "family": t[5],
                    "genus": t[6],
                    "read_count": 820 + (idx * 193) % 5100,
                    "confidence": round(0.95 + (idx % 5) * 0.01, 3),
                    "dna_sequence": t[7],
                    "culturally_significant_species": t[8],
                }
            )

    ds2_labels = [l for l in LOCAL_CONTEXTS_CATALOG if l["code"] in {"BC_P", "BC_CV", "BC_RU", "TK_A", "TK_CS"}]
    ds2_imb = {
        "governing_authority": comm.name,
        "fpic_status": "Verified under Tribal Resolution #2026-09 (Fictional)",
        "fpic_agreement_id": agr_upload.id,
        "traditional_territory": "Tidelands Estuary & Saltmarsh",
        "custodian_contact": comm.custodian_contact,
    }
    ds2_val = validate_faire_payload(
        project_metadata=ds2_proj,
        samples=ds2_samples_raw,
        detections=ds2_detections_raw,
        indigenous_bundle=ds2_imb,
        tk_bc_labels=ds2_labels,
    )
    ds2_xlsx = build_fairesheets_xlsx(
        project_metadata=ds2_proj, samples=ds2_samples_raw, detections=ds2_detections_raw
    )
    ds2_raw_uri = store.put_bytes(
        ObjectStore.build_community_key(comm.slug, "raw", "TCSC-EST-2026-COI_FAIReSheets.xlsx"),
        ds2_xlsx,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    ds2 = Dataset(
        id="ds-estuary-002",
        project_id="TCSC-EST-2026-COI",
        community_id=comm.id,
        title="Tidelands Eelgrass & Smelt Estuary eDNA Monitoring",
        plain_summary=(
            "20 tidal estuary water samples profiling forage fish, crab, and native oyster biodiversity via COI "
            "metabarcoding. Community has set tier to 'Open with Attribution' (10 km public grid; 1 ancestral clam garden excluded)."
        ),
        ecosystem_type="estuary",
        collection_summary="1.0 L brackish tidal water captured on Sterivex 0.22 µm filters across eelgrass meadows; COI metabarcoding.",
        default_consent_tier="open_with_attribution",
        external_precision_override="10km_grid",
        sovereignty_label="Tribal Sovereign Data — Open with Attribution & Local Contexts BC/TK Labels",
        tk_bc_labels=ds2_labels,
        indigenous_metadata_bundle=ds2_imb,
        faire_project_metadata=ds2_proj,
        faire_field_names=ds2_val["present_faire_terms"],
        faire_validation_report=ds2_val,
        zone_state="raw_only",
        raw_storage_key=ds2_raw_uri,
        last_governance_note="Approved for coarsened 10 km biodiversity sharing with attribution; sample EST-S14 restricted.",
    )
    db.add(ds2)
    db.flush()

    ds2_sample_map: dict[str, Sample] = {}
    for s in ds2_samples_raw:
        is_sens = bool(s["_culturally_sensitive"])
        samp_obj = Sample(
            dataset_id=ds2.id,
            samp_name=s["samp_name"],
            event_date=s["eventDate"],
            decimal_latitude=s["decimalLatitude"],
            decimal_longitude=s["decimalLongitude"],
            coordinate_uncertainty_in_meters=6.0,
            geo_loc_name=s["geo_loc_name"],
            habitat=s["habitat"],
            env_broad_scale=s["env_broad_scale"],
            env_local_scale=s["env_local_scale"],
            env_medium=s["env_medium"],
            samp_collect_device=s["samp_collect_device"],
            water_volume_filtered_ml=s["samp_vol_we_dna_ext"],
            target_gene="COI",
            sequencing_lab="Native Waters Molecular Lab (Tribal Facility)",
            information_withheld=s["informationWithheld"],
            data_generalization=s["dataGeneralization"],
            location_precision_override="withheld" if is_sens else None,
            culturally_sensitive=is_sens,
            cultural_sensitivity_note=s["_sensitivity_note"],
        )
        db.add(samp_obj)
        ds2_sample_map[s["samp_name"]] = samp_obj
    db.flush()

    pop_gen_flagged = 0
    for d in ds2_detections_raw:
        is_pop_gen = False
        if (
            pop_gen_flagged < 2
            and d["samp_name"] != "EST-S14"
            and not d["culturally_significant_species"]
            and d["scientific_name"] == "Clupea pallasii"
        ):
            is_pop_gen = True
            pop_gen_flagged += 1
        db.add(
            Detection(
                sample_id=ds2_sample_map[d["samp_name"]].id,
                dataset_id=ds2.id,
                asv_id=d["asv_id"],
                scientific_name=d["scientific_name"],
                vernacular_name=d["vernacular_name"],
                class_name=d["class_name"],
                order_name=d["order_name"],
                family=d["family"],
                genus=d["genus"],
                read_count=d["read_count"],
                confidence=d["confidence"],
                assay_name="Leray-XT-COI",
                target_gene="COI",
                dna_sequence=d["dna_sequence"],
                pcr_primer_forward=ds2_proj["pcr_primer_forward"],
                pcr_primer_reverse=ds2_proj["pcr_primer_reverse"],
                culturally_significant_species=d["culturally_significant_species"],
                population_genetics_sensitive=is_pop_gen,
            )
        )

    # Seed 1 quarantined incidental Human DNA detection on EST-S01 (excluded automatically from DwC-A & external views)
    db.add(
        Detection(
            sample_id=ds2_sample_map["EST-S01"].id,
            dataset_id=ds2.id,
            asv_id="ASV_HUMAN_Q01",
            scientific_name="Homo sapiens",
            vernacular_name="Human (Incidental By-Catch — Quarantined)",
            class_name="Mammalia",
            order_name="Primates",
            family="Hominidae",
            genus="Homo",
            read_count=42,
            confidence=0.999,
            assay_name="Leray-XT-COI",
            target_gene="COI",
            dna_sequence="REDACTED_QUARANTINED_HUMAN_COI_READ_PLACEHOLDER",
            pcr_primer_forward=ds2_proj["pcr_primer_forward"],
            pcr_primer_reverse=ds2_proj["pcr_primer_reverse"],
            culturally_significant_species=False,
            human_dna_detected=True,
            population_genetics_sensitive=False,
        )
    )
    db.flush()

    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="data_steward",
        action_type="DATASET_INGESTED",
        target_objects={"dataset_id": ds1.id, "project_id": ds1.project_id, "samples": 22, "tier": "request"},
        policy_version_id="v1",
        rationale="Ingested FAIRe stream eDNA survey with 2 culturally sensitive sample overrides.",
    )
    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="data_steward",
        action_type="DATASET_INGESTED",
        target_objects={
            "dataset_id": ds2.id,
            "project_id": ds2.project_id,
            "samples": 20,
            "tier": "open_with_attribution",
        },
        policy_version_id="v1",
        rationale="Ingested FAIRe estuary eDNA survey with Local Contexts BC/TK Labels.",
    )

    # Harmonize both datasets in dedicated workspace per community opt-in
    harmonize_dataset_into_zone(
        db,
        community=comm,
        dataset=ds1,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="data_steward",
        store=store,
    )
    harmonize_dataset_into_zone(
        db,
        community=comm,
        dataset=ds2,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="data_steward",
        store=store,
    )

    # 8. Seed D4I Fig. 2 & Fig. 3 Request #1: Approved Secured Workspace for Group A (Maya approved, Evan NOT approved!)
    agr_use_doc = {
        "agreement_type": "data_transfer_ownership_and_use",
        "research_group": "Group A",
        "approved_individuals": ["usr-res-maya"],
        "excluded_individuals": ["usr-res-evan"],
        "download_disabled": True,
        "report_results_back_required": True,
        "gate3_review_required_for_all_outputs": True,
    }
    agr_use_uri = store.put_bytes(
        ObjectStore.build_community_key(comm.slug, "agreements", "agr_groupA_use_2026.json"),
        json.dumps(agr_use_doc, indent=2).encode("utf-8"),
        "application/json",
    )
    agr_use = Agreement(
        id="agr-use-group-a",
        community_id=comm.id,
        agreement_type="data_transfer_ownership_and_use",
        title="Data Transfer, Retained Tribal Ownership & Workspace Use Agreement — Group A",
        status="executed",
        counterparty_name="Pacific Watershed Genomics Lab (Group A)",
        research_group_name="Group A",
        approved_user_ids=["usr-res-maya"],
        dataset_ids=[ds1.id, ds2.id],
        terms_json=agr_use_doc,
        storage_key=agr_use_uri,
        signed_by_community="Nadia Tahoma, Data Steward",
        signed_by_counterparty="Dr. Maya Lin, Principal Investigator",
        valid_until=datetime.now(timezone.utc) + timedelta(days=180),
    )
    db.add(agr_use)
    db.flush()

    req1 = ResearchRequest(
        id="req-group-a-001",
        community_id=comm.id,
        requester_user_id="usr-res-maya",
        requester_name="Dr. Maya Lin",
        requester_organization="Pacific Watershed Genomics Lab",
        research_group_name="Group A",
        project_title="Seasonal Thermal Refugia & Salmonid Presence Modeling",
        dataset_ids=[ds1.id, ds2.id],
        status="workspace_active",
        current_gate="ACTIVE_WORKSPACE",
        initial_summary_paragraph=(
            "We request workspace access to harmonized 12S and COI detections to model thermal refugia for juvenile "
            "Chinook and Coho salmon in partnership with Tidelands fisheries staff."
        ),
        detailed_objectives_and_methods=(
            "Compare riffle vs. off-channel pool salmonid ASV richness inside the TDR virtual workspace without "
            "exporting raw coordinates or sequences."
        ),
        requested_scope="Harmonized richness and presence tables inside workspace; 1 km coarsened stream coordinates.",
        requested_team_user_ids=["usr-res-maya", "usr-res-evan"],
        approved_team_user_ids=["usr-res-maya"],
        requested_duration_days=180,
        benefit_sharing_statement="Co-author habitat restoration brief with Community Fisheries staff; fund two summer Tribal youth eDNA internships.",
        reciprocity_and_reporting_plan="Present quarterly findings to Tidelands Stewardship Council before any Gate 3 output request.",
        agreement_id=agr_use.id,
        standing_conditions="Per-person approval granted ONLY to Dr. Maya Lin (Dr. Evan Ross pending Indigenous data ethics training). Sacred pool FW-S07 excluded.",
        results_reports=[
            {
                "submitted_at_utc": datetime.now(timezone.utc).isoformat(),
                "submitted_by": "Dr. Maya Lin",
                "summary_title": "Preliminary Riffle vs. Pool Salmonid Richness Brief",
                "findings_plain_language": "Off-channel pools showed 1.4x higher Coho salmon read presence during late-August warm spells.",
                "community_benefit_outcomes": "Shared restoration priority map directly with Community Fisheries Biologist Iris Kitsap.",
            }
        ],
    )
    db.add(req1)
    db.flush()

    db.add_all(
        [
            GateReviewRecord(
                community_id=comm.id,
                request_id=req1.id,
                gate="GATE_1",
                governance_body_code="program_coordinator",
                reviewer_user_id="usr-coord-jordan",
                reviewer_name="Jordan Reyes (TDR Program Coordinator)",
                decision="approved",
                notes="Fits repository 12S/COI holdings; invited Detailed Research Request.",
            ),
            GateReviewRecord(
                community_id=comm.id,
                request_id=req1.id,
                gate="GATE_2",
                governance_body_code="data_access_and_use_committee",
                reviewer_user_id="usr-dauc-leilani",
                reviewer_name="Dr. Leilani Kealoha (DAUC Voting Chair)",
                decision="recommended_approval",
                notes="Strong co-production plan. Recommend approving Dr. Maya Lin only until colleague completes IndigiData ethics training.",
            ),
            GateReviewRecord(
                community_id=comm.id,
                request_id=req1.id,
                gate="GATE_2",
                governance_body_code="governing_tribal_nation",
                reviewer_user_id="usr-steward-nadia",
                reviewer_name="Nadia Tahoma (Data Steward)",
                decision="approved",
                notes="Approved by Tribal Council with per-person workspace access for Dr. Maya Lin only; download disabled.",
            ),
        ]
    )

    ws1 = SecuredWorkspace(
        id="ws-group-a-001",
        request_id=req1.id,
        community_id=comm.id,
        agreement_id=agr_use.id,
        workspace_name="Group A — Salmonid Thermal Refugia Secured Workspace",
        research_group_name="Group A",
        dataset_ids=[ds1.id, ds2.id],
        approved_user_ids=["usr-res-maya"],
        download_disabled=True,
        status="active",
    )
    db.add(ws1)

    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="tribal_decision_maker",
        action_type="GATE2_APPROVED_WORKSPACE_PROVISIONED",
        target_objects={
            "request_id": req1.id,
            "workspace_id": ws1.id,
            "agreement_id": agr_use.id,
            "approved_user_ids": ["usr-res-maya"],
            "denied_or_deferred_group_members": ["usr-res-evan"],
        },
        policy_version_id="v1",
        rationale="Provisioned download-disabled workspace for Group A (Dr. Maya Lin only).",
    )

    # 9. Seed Request #2 in Inbox (Gate 2 awaiting DAUC & Tribal review) & Request #3 (Gate 1 pending triage)
    req2 = ResearchRequest(
        id="req-group-b-002",
        community_id=comm.id,
        requester_user_id="usr-res-samira",
        requester_name="Dr. Samira Patel",
        requester_organization="Coastal Restoration Institute",
        research_group_name="Group B",
        project_title="Eelgrass Meadow Forage Fish Diversity Baseline",
        dataset_ids=[ds2.id],
        status="gate2_tribal_review",
        current_gate="GATE_2",
        initial_summary_paragraph=(
            "We seek workspace access to the Tidelands Estuary COI dataset to compare forage fish presence inside "
            "restored eelgrass beds versus bare mudflats."
        ),
        detailed_objectives_and_methods=(
            "Run community-approved richness comparisons across 20 Sterivex stations inside the secured TDR workspace."
        ),
        requested_scope="Estuary COI presence/absence and read count summaries at 1 km workspace precision.",
        requested_team_user_ids=["usr-res-samira"],
        requested_duration_days=120,
        benefit_sharing_statement="Provide open-source eelgrass monitoring training and share restoration grant funding with Tidelands stewardship crew.",
        reciprocity_and_reporting_plan="Deliver plain-language community poster and full results briefing prior to any Gate 3 product request.",
    )
    db.add(req2)
    db.flush()
    db.add_all(
        [
            GateReviewRecord(
                community_id=comm.id,
                request_id=req2.id,
                gate="GATE_1",
                governance_body_code="program_coordinator",
                reviewer_user_id="usr-coord-jordan",
                reviewer_name="Jordan Reyes (TDR Program Coordinator)",
                decision="approved",
                notes="Aligned with Estuary COI survey; invited Detailed Research Request.",
            ),
            GateReviewRecord(
                community_id=comm.id,
                request_id=req2.id,
                gate="GATE_2",
                governance_body_code="data_access_and_use_committee",
                reviewer_user_id="usr-dauc-leilani",
                reviewer_name="Dr. Leilani Kealoha (DAUC Voting Chair)",
                decision="recommended_approval",
                notes="Complete methodology and clear reciprocity plan. Forwarded to Tidelands Stewardship Council for final Tribal decision.",
            ),
        ]
    )

    req3 = ResearchRequest(
        id="req-group-c-003",
        community_id=comm.id,
        requester_user_id="usr-res-evan",
        requester_name="Dr. Evan Ross",
        requester_organization="Pacific Watershed Genomics Lab",
        research_group_name="Group A",
        project_title="Broad Watershed Amphibian Metabarcoding Scan",
        dataset_ids=[ds1.id],
        status="gate1_pending",
        current_gate="GATE_1",
        initial_summary_paragraph=(
            "Requesting initial fit check to examine Coastal giant salamander (Dicamptodon tenebrosus) detections "
            "across upper headwater reaches of Cedar-Fall Creek."
        ),
    )
    db.add(req3)

    # 10. Seed Gate 3 Community-Initiated OBIS & GBIF Release on Dataset 2 (Estuary)
    ds2_samples = list(db.scalars(select(Sample).where(Sample.dataset_id == ds2.id)).all())
    ds2_dets = list(db.scalars(select(Detection).where(Detection.dataset_id == ds2.id)).all())
    dwca_bundle = build_darwin_core_archive(
        community=comm,
        dataset=ds2,
        samples=ds2_samples,
        detections=ds2_dets,
        policy=policy,
        target_portal="OBIS_AND_GBIF",
    )

    prod_req = ResearchProductRequest(
        id="prod-estuary-obis-gbif-001",
        community_id=comm.id,
        dataset_id=ds2.id,
        requested_by_user_id="usr-steward-nadia",
        requested_by_name="Nadia Tahoma (Data Steward)",
        initiated_by_community=True,
        product_type="obis_and_gbif_dwca_release",
        title="2026 Tidelands Estuary Coarsened Biodiversity Release (OBIS & GBIF)",
        product_overview=(
            "Community-initiated Darwin Core Archive + DNADerivedData release coarsened to 10 km grid, "
            "excluding ancestral clam garden station EST-S14 and culturally sensitive Eulachon records, with Local Contexts BC/TK Labels."
        ),
        product_payload_preview={
            "target_portal": "OBIS_AND_GBIF",
            "applied_tier": dwca_bundle["applied_tier"],
            "applied_precision": dwca_bundle["applied_precision"],
            "exported_record_count": dwca_bundle["exported_record_count"],
            "excluded_sensitive_count": dwca_bundle["excluded_sensitive_count"],
            "excluded_human_dna_count": dwca_bundle["excluded_human_dna_count"],
            "redacted_haplotype_count": dwca_bundle["redacted_haplotype_count"],
        },
        status="approved",
        decided_at=datetime.now(timezone.utc),
    )
    db.add(prod_req)
    db.flush()

    db.add_all(
        [
            GateReviewRecord(
                community_id=comm.id,
                product_request_id=prod_req.id,
                gate="GATE_3",
                governance_body_code="data_access_and_use_committee",
                reviewer_user_id="usr-dauc-leilani",
                reviewer_name="Dr. Leilani Kealoha (DAUC Voting Chair)",
                decision="recommended_approval",
                notes="Verified 10 km coordinate coarsening, exclusion of station EST-S14, and EML/dynamicProperties TK & BC Labels.",
            ),
            GateReviewRecord(
                community_id=comm.id,
                product_request_id=prod_req.id,
                gate="GATE_3",
                governance_body_code="governing_tribal_nation",
                reviewer_user_id="usr-steward-nadia",
                reviewer_name="Nadia Tahoma (Data Steward)",
                decision="approved",
                notes="Approved by governing community for OBIS & GBIF publication.",
            ),
        ]
    )

    rel_key = ObjectStore.build_community_key(
        comm.slug, "releases", f"{ds2.project_id}_OBIS_GBIF_{dwca_bundle['payload_sha256'][:10]}.zip"
    )
    rel_uri = store.put_bytes(rel_key, dwca_bundle["archive_bytes"], "application/zip")

    pub_ledger = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="data_steward",
        action_type="DWCA_PUBLISHED_OBIS_GBIF",
        target_objects={
            "dataset_id": ds2.id,
            "product_request_id": prod_req.id,
            "target_portal": "OBIS_AND_GBIF",
            "payload_sha256": dwca_bundle["payload_sha256"],
            "exported_record_count": dwca_bundle["exported_record_count"],
            "excluded_sensitive_count": dwca_bundle["excluded_sensitive_count"],
            "applied_precision": dwca_bundle["applied_precision"],
        },
        policy_version_id="v1",
        rationale="Gate 3 approved Darwin Core Archive + DNADerivedData exported with BC/TK Labels.",
    )

    rel = PublishedRelease(
        id="rel-estuary-001",
        community_id=comm.id,
        dataset_id=ds2.id,
        product_request_id=prod_req.id,
        target_portal="OBIS_AND_GBIF",
        applied_tier=dwca_bundle["applied_tier"],
        applied_precision=dwca_bundle["applied_precision"],
        exported_record_count=dwca_bundle["exported_record_count"],
        excluded_sensitive_count=dwca_bundle["excluded_sensitive_count"],
        exported_occurrence_ids=dwca_bundle["exported_occurrence_ids"],
        storage_key=rel_uri,
        payload_sha256=dwca_bundle["payload_sha256"],
        network_publish_status="stubbed_archive_ready",
        external_tracking_ids={
            "gbif_stub_dataset_key": "gbif-pilot-tcsc-est-2026",
            "obis_stub_node_id": "obis-usa-tribal-pilot-001",
        },
        status="published",
        ledger_entry_hash=pub_ledger.entry_hash,
    )
    db.add(rel)
    prod_req.release_id = rel.id
    db.flush()

    # 11. Seed Adams et al. (2026) Ecosystem Governance Entities:
    #     - Cultural Competency Certifications (Box 1 6-competency model)
    #     - Historical approved Re-Consent Event
    #     - Multi-Territory Co-Consent records (all approved for seeded datasets)
    #     - Governed Walled-Garden Reference Library + 4 Voucher Sequences (2 taonga)
    box1_competencies = [
        "Indigenous Data Sovereignty & CARE/OCAP Principles",
        "Free, Prior, and Informed Consent (FPIC) & Dynamic Re-Consent",
        "Local Contexts TK/BC Labels & Provenance Attribution",
        "Culturally Sensitive Species & Sacred Site Protection",
        "Reciprocity, Co-Production & Benefit-Sharing Protocols",
        "Human DNA By-Catch & Population-Genetics Privacy Safeguards",
    ]
    db.add_all(
        [
            CulturalCertification(
                id="cert-maya-001",
                community_id=comm.id,
                subject_type="researcher",
                subject_id="usr-res-maya",
                subject_name="Dr. Maya Lin (Group A — Approved Researcher)",
                organization="Pacific Watershed Genomics Lab",
                issuing_body="Pan-Tribal eDNA Oversight Rōpū",
                competencies_verified=box1_competencies,
                status="active",
                expires_at=datetime.now(timezone.utc) + timedelta(days=365),
            ),
            CulturalCertification(
                id="cert-samira-001",
                community_id=comm.id,
                subject_type="researcher",
                subject_id="usr-res-samira",
                subject_name="Dr. Samira Patel (Group B — Applicant)",
                organization="Coastal Restoration Institute",
                issuing_body="Pan-Tribal eDNA Oversight Rōpū",
                competencies_verified=box1_competencies,
                status="active",
                expires_at=datetime.now(timezone.utc) + timedelta(days=365),
            ),
            CulturalCertification(
                id="cert-evan-001",
                community_id=comm.id,
                subject_type="researcher",
                subject_id="usr-res-evan",
                subject_name="Dr. Evan Ross (Group A — Unapproved Colleague)",
                organization="Pacific Watershed Genomics Lab",
                issuing_body="Pan-Tribal eDNA Oversight Rōpū",
                competencies_verified=box1_competencies[:2],
                status="suspended",
                revocation_reason="Pending completion of remaining 4 IndigiData cultural competency modules.",
                expires_at=datetime.now(timezone.utc) + timedelta(days=180),
            ),
        ]
    )

    db.add(
        ReconsentEvent(
            id="reconsent-hist-001",
            community_id=comm.id,
            workspace_id=ws1.id,
            request_id=req1.id,
            dataset_id=ds1.id,
            trigger_type="steward_turnover",
            status="approved",
            summary="Re-confirmed standing workspace authorization following annual Tidelands Data Steward handover.",
            triggered_by_user_id="usr-steward-nadia",
            triggered_by_name="Nadia Tahoma (Data Steward)",
            decided_by_name="Nadia Tahoma (Data Steward)",
            decision_notes="Reviewed Group A agreement and confirmed continuing alignment with watershed priorities.",
            decided_at=datetime.now(timezone.utc),
        )
    )

    db.add_all(
        [
            TerritoryCoConsent(
                id="tc-fw-001",
                community_id=comm.id,
                dataset_id=ds1.id,
                territory_name="Upper Cedar-Fall Shared Headwaters (Fictional Neighboring Basin)",
                authority_name="Headwater Ridge Stewardship Council (Fictional Demo Authority)",
                status="approved",
                is_interim_delegation=False,
                notes="Joint headwater co-consent recorded for 2026 salmonid and lamprey monitoring.",
                decided_by_name="Nadia Tahoma (Data Steward)",
                decided_at=datetime.now(timezone.utc),
            ),
            TerritoryCoConsent(
                id="tc-est-001",
                community_id=comm.id,
                dataset_id=ds2.id,
                territory_name="Tidelands Outer Estuary Shared Reach (Fictional Neighboring Stewardship)",
                authority_name="Outer Sound Coastal Collective (Fictional Demo Authority)",
                status="approved",
                is_interim_delegation=False,
                notes="Co-consent approved with 10 km spatial generalization and clam garden exclusion.",
                decided_by_name="Nadia Tahoma (Data Steward)",
                decided_at=datetime.now(timezone.utc),
            ),
        ]
    )

    ref_lib = ReferenceLibrary(
        id="reflib-tidelands-001",
        community_id=comm.id,
        name="Tidelands Regional 12S/COI Voucher Reference Library",
        description=(
            "Sovereign walled-garden voucher reference database curated by Tidelands fisheries biologists "
            "for in-workspace taxonomic assignment without exporting sequences to public repositories."
        ),
        consent_tier="request",
        status="active",
        approved_workspace_ids=[ws1.id],
        tk_bc_labels=ds1_labels,
    )
    db.add(ref_lib)
    db.flush()

    db.add_all(
        [
            ReferenceSequence(
                id="refseq-001",
                library_id=ref_lib.id,
                accession_code="TCSC-VOUCH-12S-001",
                scientific_name="Oncorhynchus tshawytscha",
                vernacular_name="Chinook salmon",
                target_gene="12S rRNA",
                dna_sequence="CTAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCAAGTTGAT",
                taonga_species=True,
                provenance_territory="Upper Cedar-Fall Watershed (Fictional)",
            ),
            ReferenceSequence(
                id="refseq-002",
                library_id=ref_lib.id,
                accession_code="TCSC-VOUCH-12S-002",
                scientific_name="Entosphenus tridentatus",
                vernacular_name="Pacific lamprey",
                target_gene="12S rRNA",
                dna_sequence="CACGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCTAGTTGAA",
                taonga_species=True,
                provenance_territory="Upper Cedar-Fall Watershed (Fictional)",
            ),
            ReferenceSequence(
                id="refseq-003",
                library_id=ref_lib.id,
                accession_code="TCSC-VOUCH-12S-003",
                scientific_name="Oncorhynchus mykiss",
                vernacular_name="Steelhead / Rainbow trout",
                target_gene="12S rRNA",
                dna_sequence="CTAGGGTTGGTAAATTTCGTGCCAGCCACCGCGGTTATACGAGAGGCCCAAGCTGAT",
                taonga_species=False,
                provenance_territory="Cedar-Fall Creek Reach 2 (Fictional)",
            ),
            ReferenceSequence(
                id="refseq-004",
                library_id=ref_lib.id,
                accession_code="TCSC-VOUCH-COI-004",
                scientific_name="Clupea pallasii",
                vernacular_name="Pacific herring",
                target_gene="COI",
                dna_sequence="CCTCAACCAACCACAAAGACATTGGCACCCTCTACCTTGTATTTGGTGCCTGAGCCG",
                taonga_species=False,
                provenance_territory="Tidelands Estuary & Saltmarsh (Fictional)",
            ),
        ]
    )
    db.flush()

    # 11b. Seed fictional Benefit-Sharing Obligation (non-monetary capacity tier, Fox NEJM 2020)
    db.add(
        BenefitSharingObligation(
            id="bso-group-a-training-001",
            community_id=comm.id,
            request_id=ws1.request_id,
            agreement_id=ws1.agreement_id,
            dataset_id=ws1.dataset_ids[0] if ws1.dataset_ids else None,
            obligation_tier="non_monetary_capacity",
            commercial_use_declared=False,
            dsi_derived=True,
            description=(
                "Deliver two hands-on watershed eDNA bioinformatics training workshops for Tidelands fisheries staff "
                "and co-author plain-language restoration briefs with community stewards."
            ),
            monetary_terms_summary="",
            fulfillment_status="in_progress",
            fulfillment_evidence="Workshop 1 scheduled with Tidelands Fisheries Team; training syllabus shared.",
            created_by_user_id="usr-steward-nadia",
            created_by_name="Nadia Tahoma (Data Steward)",
        )
    )
    db.flush()

    # 12. Run initial encrypted SFTP backup sync (D4I Fig. 2 secondary backup server)
    bkp = sync_encrypted_community_backup(db, comm, store=store)
    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id="usr-steward-nadia",
        actor_name="Nadia Tahoma (Data Steward)",
        actor_role="data_steward",
        action_type="ENCRYPTED_PARTNER_BACKUP_SYNCED",
        target_objects={
            "backup_id": bkp.id,
            "bundle_sha256": bkp.bundle_sha256,
            "transport_method": bkp.transport_method,
            "remote_sftp_path": bkp.remote_sftp_path,
        },
        policy_version_id="v1",
        rationale="Initial AES-256-GCM encrypted backup synced to partner backup server.",
    )

    db.commit()
    return True
