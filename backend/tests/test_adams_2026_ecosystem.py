import csv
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
    db_path = tmp_path / "test_adams_ecosystem.db"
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
        yield {"client": client, "tmp_path": tmp_path}


def _assert_ledger_valid(client: TestClient):
    resp = client.get("/api/ledger/export.json", headers={"X-Demo-User": "steward_nadia"})
    assert resp.status_code == 200
    bundle = resp.json()
    assert bundle["verification"]["valid"] is True
    return bundle


def test_1_cultural_competency_certification_and_decertification(test_env):
    client: TestClient = test_env["client"]

    # 1. Overview exposes seeded certifications (Maya active 6/6, Samira active 6/6, Evan suspended 2/6)
    ov = client.get("/api/ecosystem/overview", headers={"X-Demo-User": "steward_nadia"})
    assert ov.status_code == 200
    certs = ov.json()["certifications"]
    by_id = {c["id"]: c for c in certs}
    assert by_id["cert-maya-001"]["status"] == "active"
    assert by_id["cert-maya-001"]["competency_count"] == 6
    assert by_id["cert-samira-001"]["status"] == "active"
    assert by_id["cert-evan-001"]["status"] == "suspended"
    assert by_id["cert-evan-001"]["competency_count"] == 2

    # 2. Non-steward cannot issue certifications
    denied_issue = client.post(
        "/api/ecosystem/certifications",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "subject_type": "data_generator",
            "subject_id": "lab-ext-001",
            "subject_name": "Unauthorized Lab Self-Cert",
            "competencies_verified": ["c1", "c2", "c3", "c4", "c5", "c6"],
        },
    )
    assert denied_issue.status_code == 403

    # 3. Steward issues a data_generator certification
    issued = client.post(
        "/api/ecosystem/certifications",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "community_id": "comm-tcsc-fictional",
            "subject_type": "data_generator",
            "subject_id": "lab-native-waters-001",
            "subject_name": "Native Waters Molecular Lab",
            "organization": "Tidelands Tribal Lab",
            "competencies_verified": ["c1", "c2", "c3", "c4", "c5", "c6"],
        },
    )
    assert issued.status_code == 200
    assert issued.json()["certification"]["status"] == "active"
    assert issued.json()["ledger_entry_hash"]

    # 4. Maya can enter her active workspace while certified
    assert client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"}).status_code == 200

    # 5. Steward decertifies Maya -> immediately revokes her workspace & agreement access
    decert = client.post(
        "/api/ecosystem/certifications/cert-maya-001/decertify",
        headers={"X-Demo-User": "steward_nadia"},
        json={"reason": "Breach of community attribution protocol during external presentation."},
    )
    assert decert.status_code == 200
    d_body = decert.json()
    assert d_body["status"] == "decertified"
    assert "ws-group-a-001" in d_body["revoked_workspace_ids"]
    assert "agr-use-group-a" in d_body["affected_agreement_ids"]

    # Maya is now blocked from her workspace
    maya_after = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"})
    assert maya_after.status_code == 403

    bundle = _assert_ledger_valid(client)
    action_types = [e["action_type"] for e in bundle["entries"]]
    assert "CULTURAL_CERTIFICATION_ISSUED" in action_types
    assert "ACTOR_DECERTIFIED_AND_ACCESS_REVOKED" in action_types


def test_2_explicit_reconsent_secondary_use_and_personnel_turnover(test_env):
    client: TestClient = test_env["client"]

    # Baseline: Maya can access her workspace
    assert client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"}).status_code == 200

    # 1. Trigger a secondary-use re-consent event -> immediately blocks workspace while pending
    trig1 = client.post(
        "/api/ecosystem/reconsent",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "workspace_id": "ws-group-a-001",
            "request_id": "req-group-a-001",
            "dataset_id": "ds-freshwater-001",
            "trigger_type": "new_research_question",
            "summary": "Proposing secondary analysis of amphibian co-occurrence alongside salmonid thermal refugia.",
        },
    )
    assert trig1.status_code == 200
    ev1_id = trig1.json()["reconsent_event"]["id"]
    assert trig1.json()["reconsent_event"]["status"] == "pending_reconsent"

    blocked = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"})
    assert blocked.status_code == 403
    assert "Explicit Re-Consent Required" in blocked.json()["detail"]

    # 2. Steward approves re-consent -> workspace access is restored
    app1 = client.post(
        f"/api/ecosystem/reconsent/{ev1_id}/decide",
        headers={"X-Demo-User": "steward_nadia"},
        json={"decision": "approved", "notes": "Council approved expanded amphibian question under existing DUA."},
    )
    assert app1.status_code == 200
    assert app1.json()["reconsent_event"]["status"] == "approved"

    unblocked = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"})
    assert unblocked.status_code == 200

    # 3. Trigger personnel turnover re-consent and DENY -> workspace is revoked permanently
    trig2 = client.post(
        "/api/ecosystem/reconsent",
        headers={"X-Demo-User": "coordinator_jordan"},
        json={
            "community_id": "comm-tcsc-fictional",
            "workspace_id": "ws-group-a-001",
            "trigger_type": "researcher_turnover",
            "summary": "Lead PI transitioning institutions; re-confirmation required.",
        },
    )
    assert trig2.status_code == 200
    ev2_id = trig2.json()["reconsent_event"]["id"]

    den2 = client.post(
        f"/api/ecosystem/reconsent/{ev2_id}/decide",
        headers={"X-Demo-User": "steward_nadia"},
        json={"decision": "denied", "notes": "Declined institutional transfer; closing workspace."},
    )
    assert den2.status_code == 200
    assert den2.json()["reconsent_event"]["status"] == "denied"
    assert den2.json()["revoked_workspace_id"] == "ws-group-a-001"

    after_deny = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"})
    assert after_deny.status_code == 403

    bundle = _assert_ledger_valid(client)
    actions = [e["action_type"] for e in bundle["entries"]]
    assert "RECONSENT_EVENT_TRIGGERED" in actions
    assert "RECONSENT_EVENT_APPROVED" in actions
    assert "RECONSENT_EVENT_DENIED" in actions


def test_3_federated_governance_interim_placeholder_and_territory_coconsent(test_env):
    client: TestClient = test_env["client"]

    ov0 = client.get("/api/ecosystem/overview", headers={"X-Demo-User": "steward_nadia"}).json()
    assert ov0["governance_tier"] == "local_hapori"
    assert ov0["interim_governance_active"] is False
    assert len(ov0["territory_coconsents"]) >= 2

    # 1. Enable interim placeholder governance delegated to PAN_TRIBAL_ROPU
    interim = client.post(
        "/api/ecosystem/communities/comm-tcsc-fictional/interim-governance",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "interim_governance_active": True,
            "interim_governance_body_code": "PAN_TRIBAL_ROPU",
            "reason": "Delegating interim placeholder stewardship while local committee completes onboarding.",
        },
    )
    assert interim.status_code == 200
    assert interim.json()["interim_governance_active"] is True
    assert interim.json()["interim_governance_body_code"] == "PAN_TRIBAL_ROPU"

    # 2. Register a pending overlapping territory co-consent on ds-freshwater-001 -> blocks Maya's workspace!
    cc_add = client.post(
        "/api/ecosystem/territories/coconsent",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "community_id": "comm-tcsc-fictional",
            "dataset_id": "ds-freshwater-001",
            "territory_name": "South Ridge Shared Tributary (Fictional Overlap)",
            "authority_name": "South Ridge Watershed Authority (Fictional)",
            "status": "pending",
            "notes": "Overlapping headwater boundary requires joint co-consent.",
        },
    )
    assert cc_add.status_code == 200
    cc_id = cc_add.json()["territory_coconsent"]["id"]

    blocked = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"})
    assert blocked.status_code == 403
    assert "Multi-Territory Co-Consent" in blocked.json()["detail"]
    assert "South Ridge Shared Tributary" in blocked.json()["detail"]

    # 3. Approve the overlapping co-consent via interim delegation -> restores workspace access
    cc_dec = client.post(
        f"/api/ecosystem/territories/coconsent/{cc_id}/decide",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "status": "approved",
            "is_interim_delegation": True,
            "notes": "Approved via PAN_TRIBAL_ROPU interim placeholder delegation.",
        },
    )
    assert cc_dec.status_code == 200
    assert cc_dec.json()["territory_coconsent"]["status"] == "approved"
    assert cc_dec.json()["territory_coconsent"]["is_interim_delegation"] is True

    restored = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"})
    assert restored.status_code == 200

    bundle = _assert_ledger_valid(client)
    actions = [e["action_type"] for e in bundle["entries"]]
    assert "INTERIM_GOVERNANCE_UPDATED" in actions
    assert "TERRITORY_COCONSENT_REGISTERED" in actions
    assert "TERRITORY_COCONSENT_APPROVED" in actions


def test_4_governed_walled_garden_reference_library_and_revocation(test_env):
    client: TestClient = test_env["client"]

    # 1. Overview lists metadata only (no raw dna_sequence leak)
    ov = client.get("/api/ecosystem/overview", headers={"X-Demo-User": "researcher_maya"}).json()
    libs = ov["reference_libraries"]
    assert len(libs) == 1
    assert libs[0]["id"] == "reflib-tidelands-001"
    assert libs[0]["sequence_count"] == 4
    assert libs[0]["taonga_species_count"] == 2
    assert "CTAGGGTTGGTAAATTTCGTGCCAGC" not in json.dumps(libs)

    # 2. External researcher without workspace_id is DENIED
    no_ws = client.get(
        "/api/ecosystem/reference-libraries/reflib-tidelands-001/sequences",
        headers={"X-Demo-User": "researcher_maya"},
    )
    assert no_ws.status_code == 403

    # 3. Unapproved colleague Evan with workspace_id is DENIED
    evan_read = client.get(
        "/api/ecosystem/reference-libraries/reflib-tidelands-001/sequences?workspace_id=ws-group-a-001",
        headers={"X-Demo-User": "researcher_evan"},
    )
    assert evan_read.status_code == 403

    # 4. Approved + certified Maya with authorized workspace_id SUCCEEDS
    maya_read = client.get(
        "/api/ecosystem/reference-libraries/reflib-tidelands-001/sequences?workspace_id=ws-group-a-001",
        headers={"X-Demo-User": "researcher_maya"},
    )
    assert maya_read.status_code == 200
    body = maya_read.json()
    assert len(body["sequences"]) == 4
    assert sum(1 for s in body["sequences"] if s["taonga_species"]) == 2
    assert body["library"]["raw_download_allowed"] is False

    # 5. Community steward can inspect reference library directly
    steward_read = client.get(
        "/api/ecosystem/reference-libraries/reflib-tidelands-001/sequences",
        headers={"X-Demo-User": "steward_nadia"},
    )
    assert steward_read.status_code == 200
    assert len(steward_read.json()["sequences"]) == 4

    # 6. Steward revokes reference library -> Maya immediately denied
    rev = client.post(
        "/api/ecosystem/reference-libraries/reflib-tidelands-001/revoke",
        headers={"X-Demo-User": "steward_nadia"},
        json={"reason": "Withdrawing taonga voucher sequences from external workspace matching."},
    )
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"
    assert rev.json()["approved_workspace_ids"] == []

    maya_after = client.get(
        "/api/ecosystem/reference-libraries/reflib-tidelands-001/sequences?workspace_id=ws-group-a-001",
        headers={"X-Demo-User": "researcher_maya"},
    )
    assert maya_after.status_code == 403

    bundle = _assert_ledger_valid(client)
    actions = [e["action_type"] for e in bundle["entries"]]
    assert "REFERENCE_LIBRARY_ACCESS_DENIED" in actions
    assert "REFERENCE_LIBRARY_ACCESSED" in actions
    assert "REFERENCE_LIBRARY_REVOKED" in actions


def test_5_edna_privacy_controls_human_dna_quarantine_and_haplotype_redaction(test_env):
    client: TestClient = test_env["client"]

    # 1. Overview reports privacy guard counts
    ov = client.get("/api/ecosystem/overview", headers={"X-Demo-User": "steward_nadia"}).json()
    pg = ov["privacy_guard_summary"]
    assert pg["block_human_dna_export"] is True
    assert pg["redact_population_level_haplotypes"] is True
    assert pg["quarantined_human_dna_detections"] == 1
    assert pg["population_genetics_sensitive_detections"] == 2

    # 2. Seeded Gate-3 DwC-A release excludes Homo sapiens & redacts 2 population-genetics sensitive haplotypes
    dwca_resp = client.get("/api/releases/rel-estuary-001/download-dwca")
    assert dwca_resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(dwca_resp.content), "r") as zf:
        occ_rows = list(csv.DictReader(io.StringIO(zf.read("occurrence.txt").decode("utf-8")), delimiter="\t"))
        dna_rows = list(csv.DictReader(io.StringIO(zf.read("dna_derived_data.txt").decode("utf-8")), delimiter="\t"))

    occ_blob = json.dumps(occ_rows)
    dna_blob = json.dumps(dna_rows)
    assert "Homo sapiens" not in occ_blob
    assert "ASV_HUMAN_Q01" not in occ_blob
    assert "ASV_HUMAN_Q01" not in dna_blob

    dna_by_occ = {r["occurrenceID"]: r for r in dna_rows}
    redacted_rows = [
        r
        for r in occ_rows
        if "Population-level haplotype sequence redacted externally" in r["informationWithheld"]
    ]
    assert len(redacted_rows) == 2
    for r in redacted_rows:
        assert dna_by_occ[r["occurrenceID"]]["DNA_sequence"] == ""

    # Non-sensitive rows in open_with_attribution tier still retain their DNA_sequence
    non_redacted_with_seq = [
        r for r in dna_rows if r["DNA_sequence"] != ""
    ]
    assert len(non_redacted_with_seq) == len(dna_rows) - 2

    # 3. External workspace analysis also filters out quarantined Human DNA
    ws_body = client.get("/api/workspaces/ws-group-a-001/analyze", headers={"X-Demo-User": "researcher_maya"}).json()
    est_ds = next(d for d in ws_body["datasets"] if d["dataset_id"] == "ds-estuary-002")
    taxa_names = [t["scientific_name"] for t in est_ds["taxonomic_summary"]]
    assert "Homo sapiens" not in taxa_names

    _assert_ledger_valid(client)
