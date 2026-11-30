import csv
import hashlib
import io
import json
from pathlib import Path
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


@pytest.fixture()
def test_env(tmp_path, monkeypatch):
    db_path = tmp_path / "test_sovereign.db"
    storage_dir = tmp_path / "object_store"
    keys_dir = tmp_path / "ledger_keys"

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_path}")
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(storage_dir))
    monkeypatch.setenv("LEDGER_KEYS_DIR", str(keys_dir))
    monkeypatch.setenv("BACKUP_SFTP_ENABLED", "false")
    monkeypatch.setenv("ENABLE_DEMO_PERSONA_HEADERS", "true")

    from app import config, database

    config.get_settings.cache_clear()
    database.engine = database.make_engine(f"sqlite:///{db_path}")
    database.SessionLocal.configure(bind=database.engine)

    from app.main import app

    with TestClient(app) as client:
        yield {
            "client": client,
            "db_url": f"sqlite:///{db_path}",
            "tmp_path": tmp_path,
            "keys_dir": keys_dir,
        }


def test_1_deny_by_default_and_per_person_workspace_access(test_env):
    client: TestClient = test_env["client"]

    # 1. Public catalogue exposes ONLY lay metadata summaries (no coordinates, no sample IDs, no raw sequences)
    cat_resp = client.get("/api/public/catalogue")
    assert cat_resp.status_code == 200
    cat_data = cat_resp.json()
    assert len(cat_data["datasets"]) == 2
    serialized_cat = json.dumps(cat_data)
    assert "decimalLatitude" not in cat_data["datasets"][0]
    assert "FW-S07" not in serialized_cat
    assert "CTAGGGTTGGTAAATTTCGTGCCAGC" not in serialized_cat

    # 2. Unauthenticated caller reading dataset detail is DENIED by default and logged
    anon_read = client.get("/api/datasets/ds-freshwater-001")
    assert anon_read.status_code == 403
    assert "Denied by default" in anon_read.json()["detail"]

    # 3. External researcher (even an approved one!) attempting direct dataset read or raw file download is DENIED
    maya_direct = client.get("/api/datasets/ds-freshwater-001", headers={"X-Demo-User": "researcher_maya"})
    assert maya_direct.status_code == 403

    maya_raw_dl = client.get(
        "/api/datasets/ds-freshwater-001/raw-download", headers={"X-Demo-User": "researcher_maya"}
    )
    assert maya_raw_dl.status_code == 403
    assert "never receive or download raw eDNA files" in maya_raw_dl.json()["detail"]

    # Governing Community Data Steward CAN inspect full dataset and download raw workbook
    steward_read = client.get("/api/datasets/ds-freshwater-001", headers={"X-Demo-User": "steward_nadia"})
    assert steward_read.status_code == 200
    assert len(steward_read.json()["samples"]) == 22

    steward_dl = client.get("/api/datasets/ds-freshwater-001/raw-download", headers={"X-Demo-User": "steward_nadia"})
    assert steward_dl.status_code == 200

    # 4. D4I Fig. 2 Per-Person Workspace Enforcement:
    # Dr. Maya Lin (Group A, approved in Agreement) succeeds; Dr. Evan Ross (Group A colleague, NOT approved) is DENIED!
    maya_ws = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"})
    assert maya_ws.status_code == 200
    ws_body = maya_ws.json()
    assert ws_body["workspace"]["download_disabled"] is True
    # Sacred pool FW-S07 (per-sample override = closed) must be withheld even inside Maya's approved workspace
    fw_ds = next(d for d in ws_body["datasets"] if d["dataset_id"] == "ds-freshwater-001")
    assert fw_ds["permitted_sample_count"] == 21
    assert fw_ds["withheld_closed_sample_count"] == 1

    evan_ws = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_evan"})
    assert evan_ws.status_code == 403
    assert "Per-Person Workspace Control" in evan_ws.json()["detail"]

    # 5. Switching community mode to 'storage_only' removes all datasets from public catalogue & blocks harmonization
    mode_resp = client.patch(
        "/api/community/comm-tcsc-fictional/mode",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "participation_mode": "storage_only",
            "harmonization_opt_in": False,
            "federated_listing_enabled": False,
            "reason": "Temporarily switching repository to sovereign virtual storage only.",
        },
    )
    assert mode_resp.status_code == 200
    assert client.get("/api/public/catalogue").json()["datasets"] == []
    harm_denied = client.post(
        "/api/datasets/ds-freshwater-001/harmonize", headers={"X-Demo-User": "steward_nadia"}
    )
    assert harm_denied.status_code == 403


def test_2_tier_transforms_and_gate3_dwca_publishing(test_env):
    client: TestClient = test_env["client"]

    # 1. External researcher attempting to initiate an OBIS/GBIF release is DENIED
    res_pub = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "dataset_id": "ds-estuary-002",
            "product_type": "obis_and_gbif_dwca_release",
            "title": "Unauthorized Researcher Push",
            "product_overview": "Trying to push directly without community initiation.",
        },
    )
    assert res_pub.status_code == 403

    # 2. Steward attempting OBIS/GBIF export on Dataset 1 ('request' tier) is DENIED by policy
    req_tier_pub = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "community_id": "comm-tcsc-fictional",
            "dataset_id": "ds-freshwater-001",
            "product_type": "gbif_dwca_release",
            "title": "Attempt publish on request-tier dataset",
            "product_overview": "Should be blocked while tier is 'request'.",
        },
    )
    assert req_tier_pub.status_code == 403

    # 3. Inspect the seeded Gate-3-approved 'open_with_attribution' DwC-A on Dataset 2 (Estuary)
    dwca_resp = client.get("/api/releases/rel-estuary-001/download-dwca")
    assert dwca_resp.status_code == 200
    archive_bytes = dwca_resp.content
    computed_sha = hashlib.sha256(archive_bytes).hexdigest()

    overview = client.get("/api/community/overview", headers={"X-Demo-User": "steward_nadia"}).json()
    rel_meta = next(r for r in overview["releases"] if r["id"] == "rel-estuary-001")
    assert computed_sha == rel_meta["payload_sha256"]

    with zipfile.ZipFile(io.BytesIO(archive_bytes), "r") as zf:
        assert set(zf.namelist()) == {"occurrence.txt", "dna_derived_data.txt", "meta.xml", "eml.xml"}
        occ_rows = list(csv.DictReader(io.StringIO(zf.read("occurrence.txt").decode("utf-8")), delimiter="\t"))
        eml_text = zf.read("eml.xml").decode("utf-8")

        # Culturally sensitive station EST-S14 and culturally sensitive Eulachon must be excluded!
        occ_blob = json.dumps(occ_rows)
        assert "EST-S14" not in occ_blob
        assert "Thaleichthys pacificus" not in occ_blob

        # Coordinates must be coarsened to 0.1 degree (10km_grid, uncertainty = 11000m)
        for row in occ_rows:
            lat = float(row["decimalLatitude"])
            lon = float(row["decimalLongitude"])
            assert round(lat, 1) == lat
            assert round(lon, 1) == lon
            assert float(row["coordinateUncertaintyInMeters"]) == 11000.0
            dyn = json.loads(row["dynamicProperties"])
            assert "BC_P" in dyn["indigenousGovernance"]["tkBcLabels"]
            assert "TK_A" in dyn["indigenousGovernance"]["tkBcLabels"]

        # EML must carry Local Contexts Hub project and BC/TK Labels
        assert "lc-proj-fictional-tcsc-2026" in eml_text
        assert "BC_P" in eml_text and "TK_A" in eml_text

    # 4. Change Dataset 1 tier to 'derived_only' -> initiate Gate 3 -> DAUC + Tribal approval -> verify aggregation & ID/sequence stripping!
    upd = client.patch(
        "/api/datasets/ds-freshwater-001/governance",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "consent_tier": "derived_only",
            "reason": "Allow coarsened taxon-level watershed presence summary for GBIF pilot.",
        },
    )
    assert upd.status_code == 200

    p_create = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "community_id": "comm-tcsc-fictional",
            "dataset_id": "ds-freshwater-001",
            "product_type": "gbif_dwca_release",
            "title": "Derived-Only Coarsened Stream Taxa Summary",
            "product_overview": "Aggregated species occurrences without sample IDs or raw ASV sequences.",
        },
    )
    assert p_create.status_code == 200
    pid = p_create.json()["product_request_id"]

    # Tribal approval BEFORE DAUC review must be rejected per D4I Fig. 3 sequence
    premature = client.post(
        f"/api/products/{pid}/gate3-review",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "governance_body_code": "governing_tribal_nation",
            "decision": "approved",
            "notes": "Trying before DAUC.",
        },
    )
    assert premature.status_code == 400

    # DAUC review -> Tribal final approval
    r_dauc = client.post(
        f"/api/products/{pid}/gate3-review",
        headers={"X-Demo-User": "dauc_leilani"},
        json={
            "governance_body_code": "data_access_and_use_committee",
            "decision": "recommended_approval",
            "notes": "Verified aggregation and exclusion of sacred sites FW-S07 and FW-S18.",
        },
    )
    assert r_dauc.status_code == 200

    r_tribe = client.post(
        f"/api/products/{pid}/gate3-review",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "governance_body_code": "governing_tribal_nation",
            "decision": "approved",
            "notes": "Final sovereign approval granted for derived-only GBIF package.",
        },
    )
    assert r_tribe.status_code == 200
    new_rel_id = r_tribe.json()["release"]["release_id"]

    derived_zip = client.get(f"/api/releases/{new_rel_id}/download-dwca").content
    with zipfile.ZipFile(io.BytesIO(derived_zip), "r") as zf:
        d_occ = list(csv.DictReader(io.StringIO(zf.read("occurrence.txt").decode("utf-8")), delimiter="\t"))
        d_dna = list(csv.DictReader(io.StringIO(zf.read("dna_derived_data.txt").decode("utf-8")), delimiter="\t"))
        assert len(d_occ) > 0
        for row in d_occ:
            # Sample IDs stripped, dates coarsened to YYYY-MM, aggregated organismQuantityType
            assert row["materialSampleID"] == ""
            assert len(row["eventDate"]) == 7
            assert "aggregated" in row["organismQuantityType"]
        for row in d_dna:
            # Raw DNA sequences stripped in derived_only tier
            assert row["DNA_sequence"] == ""


def test_3_revocation_propagation_and_takedown_manifest(test_env):
    client: TestClient = test_env["client"]

    # Revoke Dataset 2 (which has an active OBIS/GBIF release AND is inside Group A's workspace)
    rev_resp = client.post(
        "/api/datasets/ds-estuary-002/revoke",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "reason": "Seasonal herring spawning protection protocol enacted by Elder Council; revoking external estuary release.",
            "new_consent_tier": "closed",
        },
    )
    assert rev_resp.status_code == 200
    rev_data = rev_resp.json()
    assert rev_data["revoked_releases_count"] == 1
    assert len(rev_data["takedown_manifests"]) == 1

    manifest = rev_data["takedown_manifests"][0]["manifest_json"]
    assert manifest["manifest_type"] == "SOVEREIGN_EDNA_TAKEDOWN_NOTICE_V1"
    assert manifest["revoked_release"]["release_id"] == "rel-estuary-001"
    assert len(manifest["revoked_release"]["revoked_occurrence_ids"]) > 0

    # Downstream DwC-A download is immediately tombstoned (410 Gone)
    dl_after = client.get("/api/releases/rel-estuary-001/download-dwca")
    assert dl_after.status_code == 410

    # Dataset 2 is no longer in the public catalogue or Group A's workspace
    pub_ids = [d["dataset_id"] for d in client.get("/api/public/catalogue").json()["datasets"]]
    assert "ds-estuary-002" not in pub_ids

    ws_after = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"}).json()
    ws_ds_ids = [d["dataset_id"] for d in ws_after["datasets"]]
    assert "ds-estuary-002" not in ws_ds_ids


def test_4_ledger_signature_verification_and_tamper_detection(test_env):
    client: TestClient = test_env["client"]
    from cli.verify_ledger import main as cli_main

    # 1. Export signed ledger JSON via API and verify via CLI -> exit code 0
    export_resp = client.get("/api/ledger/export.json", headers={"X-Demo-User": "steward_nadia"})
    assert export_resp.status_code == 200
    ledger_bundle = export_resp.json()
    assert ledger_bundle["verification"]["valid"] is True
    assert ledger_bundle["verification"]["checked_count"] >= 6

    valid_json_path = test_env["tmp_path"] / "valid_ledger.json"
    pdf_path = test_env["tmp_path"] / "audit.pdf"
    valid_json_path.write_text(json.dumps(ledger_bundle, indent=2), encoding="utf-8")

    rc_ok = cli_main(["--input", str(valid_json_path), "--export-pdf", str(pdf_path)])
    assert rc_ok == 0
    assert pdf_path.exists() and pdf_path.stat().st_size > 1500

    # 2. Tamper Attack A: Modify an entry's rationale without updating hashes -> caught!
    tampered_a = json.loads(json.dumps(ledger_bundle))
    tampered_a["entries"][2]["rationale"] = "SILENTLY ALTERED BY INSIDER"
    tampered_a_path = test_env["tmp_path"] / "tampered_payload.json"
    tampered_a_path.write_text(json.dumps(tampered_a), encoding="utf-8")
    assert cli_main(["--input", str(tampered_a_path)]) == 1

    # 3. Tamper Attack B: Recompute SHA-256 hash chain from entry 2 onward, but without the Ed25519 private key -> caught by signature verification!
    from app.services.ledger import canonical_payload_bytes

    tampered_b = json.loads(json.dumps(ledger_bundle))
    tampered_b["entries"][2]["rationale"] = "REHASHED CHAIN ATTACK"
    for idx in range(2, len(tampered_b["entries"])):
        e = tampered_b["entries"][idx]
        if idx > 0:
            e["previous_hash"] = tampered_b["entries"][idx - 1]["entry_hash"]
        raw = canonical_payload_bytes(
            sequence_id=e["sequence_id"],
            timestamp_utc=e["timestamp_utc"],
            community_id=e["community_id"],
            actor_id=e["actor_id"],
            actor_name=e["actor_name"],
            actor_role=e["actor_role"],
            action_type=e["action_type"],
            target_objects=e["target_objects"],
            policy_version_id=e["policy_version_id"],
            rationale=e["rationale"],
            previous_hash=e["previous_hash"],
        )
        e["entry_hash"] = hashlib.sha256(raw).hexdigest()
    tampered_b_path = test_env["tmp_path"] / "tampered_rehashed.json"
    tampered_b_path.write_text(json.dumps(tampered_b), encoding="utf-8")
    assert cli_main(["--input", str(tampered_b_path)]) == 1


def test_5_faire_ingest_validation_and_full_3gate_workflow(test_env):
    client: TestClient = test_env["client"]

    # 1. Download template FAIReSheets workbook and ingest it
    tpl_bytes = client.get("/api/datasets/template/fairesheets.xlsx").content
    ing_resp = client.post(
        "/api/datasets/ingest-faire",
        headers={"X-Demo-User": "steward_nadia"},
        files={
            "workbook": (
                "tributary_faire.xlsx",
                tpl_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={
            "community_id": "comm-tcsc-fictional",
            "consent_tier": "request",
            "sovereignty_label": "Tribal Headwater Sovereign Data",
            "ecosystem_type": "freshwater_stream",
            "tk_bc_label_codes": "BC_P,BC_CV,TK_A,TK_CS",
            "validate_only": "false",
        },
    )
    assert ing_resp.status_code == 200
    ing_data = ing_resp.json()
    assert ing_data["ingested"] is True
    new_ds_id = ing_data["dataset_id"]

    # 2. Walk a brand-new research application through Gate 1 -> Gate 2 -> Workspace -> Report Results Back
    g1 = client.post(
        "/api/requests/gate1",
        headers={"X-Demo-User": "researcher_samira"},
        json={
            "community_id": "comm-tcsc-fictional",
            "project_title": "Headwater Tailed Frog Amphibian Health Check",
            "research_group_name": "Group B",
            "dataset_ids": [new_ds_id],
            "initial_summary_paragraph": "Brief fit check to evaluate Coastal tailed frog presence in cold headwater seeps with Tribal biologists.",
        },
    )
    assert g1.status_code == 200
    req_id = g1.json()["request"]["id"]

    # Program coordinator approves Gate 1
    g1_dec = client.post(
        f"/api/requests/{req_id}/gate1-decision",
        headers={"X-Demo-User": "coordinator_jordan"},
        json={"decision": "approved", "notes": "16S tributary dataset matches amphibian study objective."},
    )
    assert g1_dec.status_code == 200
    assert g1_dec.json()["request"]["status"] == "gate1_approved_awaiting_detailed"

    # Researcher submits Gate 2 Detailed Request
    g2_sub = client.post(
        f"/api/requests/{req_id}/gate2-submit",
        headers={"X-Demo-User": "researcher_samira"},
        json={
            "detailed_objectives_and_methods": "Summarize Ascaphus truei presence across spring pools inside the TDR workspace.",
            "requested_scope": "Workspace summary table only; sacred seep TRIB-02 coordinates withheld.",
            "requested_team_user_ids": ["usr-res-samira"],
            "requested_duration_days": 90,
            "benefit_sharing_statement": "Co-develop youth creek amphibian field guide for Tidelands schools.",
            "reciprocity_and_reporting_plan": "Report all findings back to Data Steward before any external presentation.",
        },
    )
    assert g2_sub.status_code == 200

    # DAUC recommends approval -> Governing Tribal Nation grants final approval & provisions workspace
    assert (
        client.post(
            f"/api/requests/{req_id}/gate2-review",
            headers={"X-Demo-User": "dauc_leilani"},
            json={
                "governance_body_code": "data_access_and_use_committee",
                "decision": "recommended_approval",
                "notes": "Complete methods and strong youth benefit-sharing.",
            },
        ).status_code
        == 200
    )
    g2_final = client.post(
        f"/api/requests/{req_id}/gate2-review",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "governance_body_code": "governing_tribal_nation",
            "decision": "approved",
            "notes": "Approved by Tidelands Council for Dr. Samira Patel.",
            "approved_team_user_ids": ["usr-res-samira"],
        },
    )
    assert g2_final.status_code == 200
    ws_id = g2_final.json()["request"]["workspace_id"]
    assert ws_id is not None

    # Samira analyzes in workspace & reports results back to community
    ws_an = client.get(f"/api/workspaces/{ws_id}/analyze", headers={"X-Demo-User": "researcher_samira"})
    assert ws_an.status_code == 200

    rep = client.post(
        f"/api/requests/{req_id}/report-results",
        headers={"X-Demo-User": "researcher_samira"},
        json={
            "summary_title": "Headwater Tailed Frog Presence Summary",
            "findings_plain_language": "Confirmed healthy Ascaphus truei read abundance in cold headwater seep.",
            "community_benefit_outcomes": "Drafted illustrated creek amphibian poster with Tribal youth interns.",
        },
    )
    assert rep.status_code == 200
    assert len(rep.json()["request"]["results_reports"]) == 1


def _make_apple_numbers_quirk_xlsx(base_xlsx: bytes) -> bytes:
    """
    Rewrites an .xlsx archive so every inline string is moved into `xl/sharedStrings.xml`
    AND injects an out-of-bounds shared-string cell (`t="s"` pointing past `sharedStrings`),
    reproducing the exact `openpyxl` `IndexError: list index out of range` crash seen when
    re-exporting workbooks from Apple Numbers / third-party spreadsheet editors.
    """
    import xml.etree.ElementTree as ET

    shared: list[str] = []
    str_to_idx: dict[str, int] = {}

    def intern(s: str) -> int:
        if s not in str_to_idx:
            str_to_idx[s] = len(shared)
            shared.append(s)
        return str_to_idx[s]

    out_buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base_xlsx), "r") as zin, zipfile.ZipFile(
        out_buf, "w", zipfile.ZIP_DEFLATED
    ) as zout:
        sheet_xmls: dict[str, bytes] = {}
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename.startswith("xl/worksheets/sheet") and item.filename.endswith(".xml"):
                root = ET.fromstring(data)
                ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
                rows = list(root.iter(f"{ns}row"))
                for cell in root.iter(f"{ns}c"):
                    if cell.attrib.get("t") == "inlineStr":
                        texts = [t.text or "" for t in cell.iter(f"{ns}t")]
                        s_idx = intern("".join(texts))
                        for ch in list(cell):
                            cell.remove(ch)
                        cell.attrib["t"] = "s"
                        v_el = ET.SubElement(cell, f"{ns}v")
                        v_el.text = str(s_idx)
                # Inject a trailing sparse cell with an out-of-bounds shared string index (9999)
                if rows:
                    bad_cell = ET.SubElement(rows[-1], f"{ns}c", {"r": "Z99", "t": "s"})
                    bad_v = ET.SubElement(bad_cell, f"{ns}v")
                    bad_v.text = "9999"
                sheet_xmls[item.filename] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            elif item.filename.lower() == "xl/sharedstrings.xml":
                continue
            else:
                zout.writestr(item, data)

        for fname, xml_bytes in sheet_xmls.items():
            zout.writestr(fname, xml_bytes)

        sst_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
        sst = ET.Element(f"{{{sst_ns}}}sst", {"count": str(len(shared)), "uniqueCount": str(len(shared))})
        for s in shared:
            si = ET.SubElement(sst, f"{{{sst_ns}}}si")
            t = ET.SubElement(si, f"{{{sst_ns}}}t")
            t.text = s
        zout.writestr("xl/sharedStrings.xml", ET.tostring(sst, encoding="utf-8", xml_declaration=True))

    return out_buf.getvalue()


def test_6_apple_numbers_shared_strings_xlsx_and_override_project_id(test_env):
    import openpyxl

    client: TestClient = test_env["client"]

    # 1. Build a workbook that crashes openpyxl with IndexError: list index out of range
    tpl_bytes = client.get("/api/datasets/template/fairesheets.xlsx").content
    quirky_xlsx = _make_apple_numbers_quirk_xlsx(tpl_bytes)

    with pytest.raises(IndexError):
        wb = openpyxl.load_workbook(io.BytesIO(quirky_xlsx), data_only=True)
        for name in wb.sheetnames:
            list(wb[name].iter_rows(values_only=True))

    # 2. Verify our resilient FAIRe ingest endpoint parses and ingests it with 200 OK!
    ing_resp = client.post(
        "/api/datasets/ingest-faire",
        headers={"X-Demo-User": "steward_nadia"},
        files={
            "workbook": (
                "numbers_export.xlsx",
                quirky_xlsx,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={
            "community_id": "comm-tcsc-fictional",
            "consent_tier": "request",
            "sovereignty_label": "Tribal Sovereign Data — Numbers Export",
            "ecosystem_type": "freshwater_stream",
            "tk_bc_label_codes": "BC_P,TK_A",
            "validate_only": "false",
        },
    )
    assert ing_resp.status_code == 200
    assert ing_resp.json()["ingested"] is True
    assert ing_resp.json()["project_id"] == "TCSC-NEW-2026-16S"

    # 3. Downloading template again auto-increments project_id so repeated template uploads succeed
    tpl_bytes_2 = client.get("/api/datasets/template/fairesheets.xlsx").content
    ing_resp_2 = client.post(
        "/api/datasets/ingest-faire",
        headers={"X-Demo-User": "steward_nadia"},
        files={
            "workbook": (
                "template_second.xlsx",
                tpl_bytes_2,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={
            "community_id": "comm-tcsc-fictional",
            "consent_tier": "closed",
            "validate_only": "false",
        },
    )
    assert ing_resp_2.status_code == 200
    assert ing_resp_2.json()["ingested"] is True
    assert ing_resp_2.json()["project_id"] == "TCSC-NEW-2026-16S-2"

    # 4. Re-uploading a downloaded existing dataset with override_project_id succeeds cleanly
    existing_raw = client.get(
        "/api/datasets/ds-freshwater-001/raw-download",
        headers={"X-Demo-User": "steward_nadia"},
    ).content
    reupload_resp = client.post(
        "/api/datasets/ingest-faire",
        headers={"X-Demo-User": "steward_nadia"},
        files={
            "workbook": (
                "edited_freshwater.xlsx",
                existing_raw,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={
            "community_id": "comm-tcsc-fictional",
            "consent_tier": "closed",
            "override_project_id": "TCSC-FW-2026-12S-V2",
            "validate_only": "false",
        },
    )
    assert reupload_resp.status_code == 200
    assert reupload_resp.json()["ingested"] is True
    assert reupload_resp.json()["project_id"] == "TCSC-FW-2026-12S-V2"

    # 5. Uploading a non-xlsx file returns a helpful 400 error (never 500)
    bad_resp = client.post(
        "/api/datasets/ingest-faire",
        headers={"X-Demo-User": "steward_nadia"},
        files={"workbook": ("not_excel.xlsx", b"samp_name,lat\nA,47.1\n", "application/octet-stream")},
        data={"community_id": "comm-tcsc-fictional"},
    )
    assert bad_resp.status_code == 400
    assert "not a valid .xlsx" in bad_resp.json()["detail"]
