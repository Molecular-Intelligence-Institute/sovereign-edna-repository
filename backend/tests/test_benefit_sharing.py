from copy import deepcopy
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))


@pytest.fixture()
def test_env(tmp_path, monkeypatch):
    db_path = tmp_path / "test_benefit_sharing.db"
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


def _assert_ledger_valid(client: TestClient) -> dict:
    resp = client.get("/api/ledger/export.json", headers={"X-Demo-User": "steward_nadia"})
    assert resp.status_code == 200
    bundle = resp.json()
    assert bundle["verification"]["valid"] is True
    return bundle


def _get_estuary_dataset_id(client: TestClient) -> str:
    ov = client.get("/api/community/overview", headers={"X-Demo-User": "steward_nadia"})
    assert ov.status_code == 200
    for ds in ov.json()["datasets"]:
        if ds["ecosystem_type"] == "estuary":
            return ds["id"]
    return ov.json()["datasets"][0]["id"]


def test_default_policy_blocks_commercial_gate2_and_logs_ledger(test_env):
    client: TestClient = test_env["client"]
    ds_id = _get_estuary_dataset_id(client)

    # Submit Gate 1 as Samira (Group B)
    g1 = client.post(
        "/api/requests/gate1",
        headers={"X-Demo-User": "researcher_samira"},
        json={
            "community_id": "comm-tcsc-fictional",
            "project_title": "Commercial Enzyme Bioprospecting Pilot",
            "research_group_name": "Group B",
            "dataset_ids": [ds_id],
            "initial_summary_paragraph": (
                "Exploratory screening of estuary eDNA sequences for novel industrial enzyme candidates."
            ),
        },
    )
    assert g1.status_code == 200
    req_id = g1.json()["request"]["id"]

    # Coordinator approves Gate 1
    g1_dec = client.post(
        f"/api/requests/{req_id}/gate1-decision",
        headers={"X-Demo-User": "coordinator_jordan"},
        json={"decision": "approved", "notes": "Forwarding to Gate 2 for policy review."},
    )
    assert g1_dec.status_code == 200

    # Gate 2 submission declaring commercial bioprospecting use MUST be denied under default policy
    g2_denied = client.post(
        f"/api/requests/{req_id}/gate2-submit",
        headers={"X-Demo-User": "researcher_samira"},
        json={
            "detailed_objectives_and_methods": (
                "Mine COI/12S amplicon sequence variants for patentable biocatalyst screening."
            ),
            "requested_scope": "Estuary ASV sequence table only.",
            "requested_team_user_ids": ["usr-res-samira"],
            "requested_duration_days": 180,
            "benefit_sharing_statement": "Will offer co-authorship on any resulting publication.",
            "reciprocity_and_reporting_plan": "Annual summary memo to community stewards.",
            "commercial_use_intended": True,
            "dsi_sequence_derived": True,
            "benefit_sharing_tier": "non_monetary_capacity",
        },
    )
    assert g2_denied.status_code == 403
    assert "prohibited" in g2_denied.json()["detail"].lower()

    bundle = _assert_ledger_valid(client)
    actions = [e["action_type"] for e in bundle["entries"]]
    assert "BENEFIT_SHARING_POLICY_DENIED" in actions


def test_gate3_requires_disclosure_and_blocks_commercial_use(test_env):
    client: TestClient = test_env["client"]
    ws_resp = client.get("/api/workspaces", headers={"X-Demo-User": "researcher_maya"})
    assert ws_resp.status_code == 200
    ws = ws_resp.json()["workspaces"][0]

    # Missing commercialization_disclosure -> 403
    missing = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "workspace_id": ws["id"],
            "product_type": "workspace_summary_table",
            "title": "Salmonid Richness Table",
            "product_overview": "Summary table of species richness grouped by habitat.",
        },
    )
    assert missing.status_code == 403
    assert "disclosure" in missing.json()["detail"].lower()

    # Commercial intent disclosed while commercial_use_allowed=False -> 403
    commercial = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "workspace_id": ws["id"],
            "product_type": "workspace_summary_table",
            "title": "Patent Filing Sequence Summary",
            "product_overview": "Summary table intended for commercial product screening.",
            "commercialization_disclosure": "commercial_intent_disclosed",
            "commercial_use_intended": True,
            "dsi_sequence_derived": True,
        },
    )
    assert commercial.status_code == 403

    # Non-commercial disclosure passes
    ok = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "workspace_id": ws["id"],
            "product_type": "workspace_summary_table",
            "title": "Non-Commercial Habitat Richness Table",
            "product_overview": "Habitat richness summary table solely for restoration reporting.",
            "commercialization_disclosure": "non_commercial_only",
            "commercial_use_intended": False,
            "dsi_sequence_derived": False,
        },
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "pending_dauc"

    listed = client.get("/api/products", headers={"X-Demo-User": "steward_nadia"}).json()["product_requests"]
    match = next(p for p in listed if p["id"] == ok.json()["product_request_id"])
    assert match["commercialization_disclosure"] == "non_commercial_only"


def test_runtime_policy_update_and_milestone_royalty_tier(test_env):
    client: TestClient = test_env["client"]
    ov = client.get("/api/community/overview", headers={"X-Demo-User": "steward_nadia"}).json()
    policy_json = deepcopy(ov["active_policy"]["policy_json"])

    # Invalid tier rejected by validator
    bad_pol = deepcopy(policy_json)
    bad_pol["benefit_sharing_rules"]["required_tier"] = "made_up_tier"
    r_bad = client.put(
        "/api/community/comm-tcsc-fictional/policy",
        headers={"X-Demo-User": "steward_nadia"},
        json={"policy_json": bad_pol, "rationale": "Test invalid benefit-sharing tier validation."},
    )
    assert r_bad.status_code == 400

    # Enable commercial use ONLY with milestone_and_royalty tier
    policy_json["benefit_sharing_rules"].update(
        {
            "commercial_use_allowed": True,
            "bioprospecting_prohibited": False,
            "required_tier": "milestone_and_royalty",
        }
    )
    r_ok = client.put(
        "/api/community/comm-tcsc-fictional/policy",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "policy_json": policy_json,
            "rationale": "Permit conditional commercial DSI projects with milestone and royalty sharing.",
        },
    )
    assert r_ok.status_code == 200

    ws = client.get("/api/workspaces", headers={"X-Demo-User": "researcher_maya"}).json()["workspaces"][0]

    # Commercial Gate 3 with lower tier denied
    low_tier = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "workspace_id": ws["id"],
            "product_type": "workspace_summary_table",
            "title": "Commercial Candidate Summary (Insufficient Tier)",
            "product_overview": "Summary table for commercial partner evaluation.",
            "commercialization_disclosure": "commercial_intent_disclosed",
            "commercial_use_intended": True,
            "dsi_sequence_derived": True,
            "benefit_sharing_tier": "non_monetary_capacity",
        },
    )
    assert low_tier.status_code == 403
    assert "milestone_and_royalty" in low_tier.json()["detail"]

    # Commercial Gate 3 with matching milestone_and_royalty tier allowed
    matched = client.post(
        "/api/products/gate3",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "community_id": "comm-tcsc-fictional",
            "workspace_id": ws["id"],
            "product_type": "workspace_summary_table",
            "title": "Commercial Candidate Summary (Royalty Terms)",
            "product_overview": "Summary table with disclosed milestone and royalty benefit-sharing.",
            "commercialization_disclosure": "commercial_intent_disclosed",
            "commercial_use_intended": True,
            "dsi_sequence_derived": True,
            "benefit_sharing_tier": "milestone_and_royalty",
        },
    )
    assert matched.status_code == 200
    assert matched.json()["status"] == "pending_dauc"


def test_benefit_sharing_obligation_lifecycle_and_ledger(test_env):
    client: TestClient = test_env["client"]

    # Seeded obligation is visible
    listed = client.get(
        "/api/ecosystem/benefit-sharing",
        params={"community_id": "comm-tcsc-fictional"},
        headers={"X-Demo-User": "steward_nadia"},
    )
    assert listed.status_code == 200
    data = listed.json()
    assert data["active_policy_rules"]["commercial_use_allowed"] is False
    assert any(o["id"] == "bso-group-a-training-001" for o in data["obligations"])

    # Create a new obligation as steward
    created = client.post(
        "/api/ecosystem/benefit-sharing",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "community_id": "comm-tcsc-fictional",
            "obligation_tier": "milestone_and_royalty",
            "commercial_use_declared": False,
            "dsi_derived": True,
            "description": "5% milestone contribution to community hatchery monitoring fund if downstream product is licensed.",
            "monetary_terms_summary": "5% of gross licensing milestone payments to community stewardship trust.",
        },
    )
    assert created.status_code == 200
    ob_id = created.json()["obligation"]["id"]
    assert created.json()["obligation"]["fulfillment_status"] == "pledged"

    # Non-steward cannot mark obligation fulfilled
    denied_fulfill = client.post(
        f"/api/ecosystem/benefit-sharing/{ob_id}/status",
        headers={"X-Demo-User": "researcher_maya"},
        json={
            "fulfillment_status": "fulfilled",
            "fulfillment_evidence": "Self-attested completion.",
        },
    )
    assert denied_fulfill.status_code == 403

    # Steward verifies fulfillment
    fulfilled = client.post(
        f"/api/ecosystem/benefit-sharing/{ob_id}/status",
        headers={"X-Demo-User": "steward_nadia"},
        json={
            "fulfillment_status": "fulfilled",
            "fulfillment_evidence": "Signed trust transfer receipt #2026-0412 verified by council treasurer.",
        },
    )
    assert fulfilled.status_code == 200
    ob = fulfilled.json()["obligation"]
    assert ob["fulfillment_status"] == "fulfilled"
    assert ob["verified_by_name"] is not None
    assert ob["fulfilled_at"] is not None

    bundle = _assert_ledger_valid(client)
    actions = [e["action_type"] for e in bundle["entries"]]
    assert "BENEFIT_SHARING_OBLIGATION_RECORDED" in actions
    assert "BENEFIT_SHARING_STATUS_UPDATED" in actions
