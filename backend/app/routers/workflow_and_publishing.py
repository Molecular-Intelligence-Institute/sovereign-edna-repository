from collections import defaultdict
from datetime import datetime, timedelta, timezone
import json
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import require_actor
from app.config import get_settings
from app.database import get_db
from app.models import (
    Agreement,
    Community,
    CulturalCertification,
    Dataset,
    Detection,
    GateReviewRecord,
    PublishedRelease,
    ReconsentEvent,
    ResearchProductRequest,
    ResearchRequest,
    Sample,
    SecuredWorkspace,
    TerritoryCoConsent,
)
from app.schemas import (
    ActorContext,
    Gate1DecisionPayload,
    Gate1InitialRequestCreate,
    Gate2DetailedSubmitPayload,
    Gate3ProductRequestCreate,
    GateReviewPayload,
    ResultsReportBackPayload,
    RevocationPayload,
)
from app.services.dwca_publisher import build_darwin_core_archive
from app.services.ledger import append_ledger_entry
from app.services.policy_engine import (
    apply_spatial_precision,
    evaluate_benefit_sharing_gate,
    evaluate_dataset_read,
    evaluate_obis_gbif_publish,
    get_active_policy,
    is_community_steward_or_leader,
)
from app.services.revocation import revoke_dataset_or_tier, revoke_research_request_and_workspace
from app.services.storage import ObjectStore

router = APIRouter()


def _serialize_request(db: Session, req: ResearchRequest) -> dict:
    reviews = list(
        db.scalars(
            select(GateReviewRecord)
            .where(GateReviewRecord.request_id == req.id)
            .order_by(GateReviewRecord.created_at.asc())
        ).all()
    )
    ws = db.scalar(select(SecuredWorkspace).where(SecuredWorkspace.request_id == req.id))
    return {
        "id": req.id,
        "community_id": req.community_id,
        "requester_user_id": req.requester_user_id,
        "requester_name": req.requester_name,
        "requester_organization": req.requester_organization,
        "research_group_name": req.research_group_name,
        "project_title": req.project_title,
        "dataset_ids": req.dataset_ids,
        "status": req.status,
        "current_gate": req.current_gate,
        "initial_summary_paragraph": req.initial_summary_paragraph,
        "detailed_objectives_and_methods": req.detailed_objectives_and_methods,
        "requested_scope": req.requested_scope,
        "requested_team_user_ids": req.requested_team_user_ids,
        "approved_team_user_ids": req.approved_team_user_ids,
        "requested_duration_days": req.requested_duration_days,
        "benefit_sharing_statement": req.benefit_sharing_statement,
        "reciprocity_and_reporting_plan": req.reciprocity_and_reporting_plan,
        "agreement_id": req.agreement_id,
        "standing_conditions": req.standing_conditions,
        "results_reports": req.results_reports,
        "revocation_reason": req.revocation_reason,
        "workspace_id": ws.id if ws else None,
        "created_at": req.created_at.isoformat(),
        "reviews": [
            {
                "id": r.id,
                "gate": r.gate,
                "governance_body_code": r.governance_body_code,
                "reviewer_name": r.reviewer_name,
                "decision": r.decision,
                "notes": r.notes,
                "created_at": r.created_at.isoformat(),
            }
            for r in reviews
        ],
    }


@router.get("/api/requests")
def list_research_requests(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    governance_roles = {
        "data_steward",
        "tribal_decision_maker",
        "viewer",
        "program_coordinator",
        "dauc_member",
        "tcec_member",
        "dag_advisor",
        "tag_advisor",
    }
    if governance_roles & set(actor.roles):
        rows = list(db.scalars(select(ResearchRequest).order_by(ResearchRequest.created_at.desc())).all())
    else:
        all_rows = list(db.scalars(select(ResearchRequest).order_by(ResearchRequest.created_at.desc())).all())
        rows = [
            r
            for r in all_rows
            if r.requester_user_id == actor.user_id
            or actor.user_id in (r.requested_team_user_ids or [])
            or (actor.research_group and r.research_group_name == actor.research_group)
        ]
    return {"requests": [_serialize_request(db, r) for r in rows]}


@router.post("/api/requests/gate1")
def submit_gate1_initial_request(
    payload: Gate1InitialRequestCreate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.get(Community, payload.community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    pol = get_active_policy(db, comm.id)
    if pol is None:
        raise HTTPException(status_code=403, detail="Denied by default: no active community policy.")

    mode_rule = pol.policy_json.get("participation_modes", {}).get(comm.participation_mode, {})
    if not mode_rule.get("allow_research_requests", False):
        append_ledger_entry(
            db,
            community_id=comm.id,
            actor_id=actor.user_id,
            actor_name=actor.display_name,
            actor_role=",".join(actor.roles),
            action_type="GATE1_SUBMISSION_DENIED",
            target_objects={"dataset_ids": payload.dataset_ids},
            policy_version_id=f"v{pol.version}",
            rationale=f"Community participation mode '{comm.participation_mode}' does not accept research requests.",
        )
        db.commit()
        raise HTTPException(
            status_code=403,
            detail=f"Community participation mode '{comm.participation_mode}' does not accept research requests.",
        )

    for did in payload.dataset_ids:
        ds = db.get(Dataset, did)
        if ds is None or ds.community_id != comm.id:
            raise HTTPException(status_code=404, detail=f"Dataset '{did}' not found in community.")
        tier_rule = pol.policy_json.get("tiers", {}).get(ds.default_consent_tier, {})
        if not tier_rule.get("accepts_data_use_requests", False) or ds.status != "active":
            append_ledger_entry(
                db,
                community_id=comm.id,
                actor_id=actor.user_id,
                actor_name=actor.display_name,
                actor_role=",".join(actor.roles),
                action_type="GATE1_SUBMISSION_DENIED",
                target_objects={"dataset_id": ds.id, "tier": ds.default_consent_tier},
                policy_version_id=f"v{pol.version}",
                rationale=f"Dataset '{ds.project_id}' tier '{ds.default_consent_tier}' rejects external requests.",
            )
            db.commit()
            raise HTTPException(
                status_code=403,
                detail=f"Dataset '{ds.title}' (tier '{ds.default_consent_tier}') does not accept external data-use requests.",
            )

    req = ResearchRequest(
        community_id=comm.id,
        requester_user_id=actor.user_id,
        requester_name=actor.display_name,
        requester_organization=actor.organization or "External Institution",
        research_group_name=payload.research_group_name,
        project_title=payload.project_title,
        dataset_ids=payload.dataset_ids,
        status="gate1_pending",
        current_gate="GATE_1",
        initial_summary_paragraph=payload.initial_summary_paragraph,
        requested_team_user_ids=[actor.user_id],
    )
    db.add(req)
    db.flush()

    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="GATE1_INITIAL_REQUEST_SUBMITTED",
        target_objects={"request_id": req.id, "dataset_ids": req.dataset_ids},
        policy_version_id=f"v{pol.version}",
        rationale=req.project_title,
    )
    db.commit()
    return {"request": _serialize_request(db, req), "ledger_entry_hash": entry.entry_hash}


@router.post("/api/requests/{request_id}/gate1-decision")
def review_gate1_initial_request(
    request_id: str,
    payload: Gate1DecisionPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    req = db.get(ResearchRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")
    if "program_coordinator" not in actor.roles and not is_community_steward_or_leader(actor, req.community_id):
        raise HTTPException(
            status_code=403,
            detail="Gate 1 brief review requires Program Coordinator or governing community Data Steward role.",
        )
    if payload.decision not in {"approved", "denied"}:
        raise HTTPException(status_code=400, detail="Gate 1 decision must be 'approved' or 'denied'.")

    req.status = "gate1_approved_awaiting_detailed" if payload.decision == "approved" else "gate1_denied"
    req.current_gate = "GATE_2" if payload.decision == "approved" else "DENIED"

    db.add(
        GateReviewRecord(
            community_id=req.community_id,
            request_id=req.id,
            gate="GATE_1",
            governance_body_code="program_coordinator",
            reviewer_user_id=actor.user_id,
            reviewer_name=actor.display_name,
            decision=payload.decision,
            notes=payload.notes,
        )
    )
    pol = get_active_policy(db, req.community_id)
    entry = append_ledger_entry(
        db,
        community_id=req.community_id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type=f"GATE1_{payload.decision.upper()}",
        target_objects={"request_id": req.id, "new_status": req.status},
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.notes,
    )
    db.commit()
    return {"request": _serialize_request(db, req), "ledger_entry_hash": entry.entry_hash}


@router.post("/api/requests/{request_id}/gate2-submit")
def submit_gate2_detailed_request(
    request_id: str,
    payload: Gate2DetailedSubmitPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    req = db.get(ResearchRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")
    if req.requester_user_id != actor.user_id:
        raise HTTPException(status_code=403, detail="Only the original requester can submit the Detailed Request.")
    if req.status not in {"gate1_approved_awaiting_detailed", "gate2_changes_requested"}:
        raise HTTPException(
            status_code=400,
            detail=f"Request in status '{req.status}' cannot submit Gate 2 details (must pass Gate 1 first).",
        )

    pol = get_active_policy(db, req.community_id)
    bs_decision = evaluate_benefit_sharing_gate(
        policy=pol,
        gate="GATE_2",
        commercial_use_intended=payload.commercial_use_intended,
        dsi_sequence_derived=payload.dsi_sequence_derived,
        benefit_sharing_tier=payload.benefit_sharing_tier,
    )
    if not bs_decision.allowed:
        append_ledger_entry(
            db,
            community_id=req.community_id,
            actor_id=actor.user_id,
            actor_name=actor.display_name,
            actor_role=",".join(actor.roles),
            action_type="BENEFIT_SHARING_POLICY_DENIED",
            target_objects={
                "request_id": req.id,
                "gate": "GATE_2",
                "commercial_use_intended": payload.commercial_use_intended,
                "dsi_sequence_derived": payload.dsi_sequence_derived,
                "benefit_sharing_tier": payload.benefit_sharing_tier,
            },
            policy_version_id=bs_decision.policy_version_id,
            rationale=bs_decision.reason,
        )
        db.commit()
        raise HTTPException(status_code=403, detail=bs_decision.reason)

    req.detailed_objectives_and_methods = payload.detailed_objectives_and_methods
    req.requested_scope = payload.requested_scope
    req.requested_team_user_ids = payload.requested_team_user_ids
    req.requested_duration_days = payload.requested_duration_days
    req.benefit_sharing_statement = payload.benefit_sharing_statement
    req.reciprocity_and_reporting_plan = payload.reciprocity_and_reporting_plan
    req.status = "gate2_dauc_review"
    req.current_gate = "GATE_2"

    entry = append_ledger_entry(
        db,
        community_id=req.community_id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="GATE2_DETAILED_REQUEST_SUBMITTED",
        target_objects={"request_id": req.id, "requested_team_user_ids": req.requested_team_user_ids},
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale="Detailed Research Request submitted for DAUC and Tribal Nation review.",
    )
    db.commit()
    return {"request": _serialize_request(db, req), "ledger_entry_hash": entry.entry_hash}


@router.post("/api/requests/{request_id}/gate2-review")
def record_gate2_review_or_decision(
    request_id: str,
    payload: GateReviewPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    """
    Mirrors D4I Fig. 3 Gate 2:
      - Advisory groups (`data_advisory_group`, `tribal_advisory_group`) and `tribal_community_engagement_committee`
        can record advisory notes or committee votes.
      - `data_access_and_use_committee` reviews for completeness/fit and can recommend approval, request changes, or deny.
      - `governing_tribal_nation` holds the final binding decision! When `governing_tribal_nation` approves:
        executes a `data_transfer_ownership_and_use` Agreement and provisions a download-disabled `SecuredWorkspace`
        for the approved individuals (`approved_team_user_ids`).
    """
    req = db.get(ResearchRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")
    comm = db.get(Community, req.community_id)
    assert comm is not None

    body = payload.governance_body_code
    role_map = {
        "data_access_and_use_committee": {"dauc_member"},
        "tribal_community_engagement_committee": {"tcec_member"},
        "data_advisory_group": {"dag_advisor"},
        "tribal_advisory_group": {"tag_advisor"},
        "governing_tribal_nation": {"data_steward", "tribal_decision_maker"},
    }
    required_roles = role_map.get(body)
    if not required_roles or not (required_roles & set(actor.roles)):
        raise HTTPException(
            status_code=403,
            detail=f"Actor lacks required governance role for '{body}'.",
        )
    if body == "governing_tribal_nation" and not is_community_steward_or_leader(actor, comm.id):
        raise HTTPException(status_code=403, detail="Only the governing Tribal Nation may render final approval.")

    db.add(
        GateReviewRecord(
            community_id=comm.id,
            request_id=req.id,
            gate="GATE_2",
            governance_body_code=body,
            reviewer_user_id=actor.user_id,
            reviewer_name=actor.display_name,
            decision=payload.decision,
            notes=payload.notes,
        )
    )

    if payload.decision == "changes_requested":
        req.status = "gate2_changes_requested"
    elif payload.decision == "denied" and body in {"data_access_and_use_committee", "governing_tribal_nation"}:
        req.status = "gate2_denied"
        req.current_gate = "DENIED"
    elif body == "data_access_and_use_committee" and payload.decision in {"recommended_approval", "approved"}:
        req.status = "gate2_tribal_review"
    elif body == "governing_tribal_nation" and payload.decision == "approved":
        # Check that DAUC has reviewed first per D4I Fig. 3 sequence
        dauc_ok = db.scalar(
            select(GateReviewRecord).where(
                GateReviewRecord.request_id == req.id,
                GateReviewRecord.gate == "GATE_2",
                GateReviewRecord.governance_body_code == "data_access_and_use_committee",
                GateReviewRecord.decision.in_(["recommended_approval", "approved"]),
            )
        )
        if dauc_ok is None:
            raise HTTPException(
                status_code=400,
                detail="D4I Fig. 3 requires Data Access and Use Committee review before final Tribal Nation approval.",
            )

        approved_people = (
            payload.approved_team_user_ids
            if payload.approved_team_user_ids is not None
            else (req.requested_team_user_ids or [req.requester_user_id])
        )
        req.approved_team_user_ids = approved_people
        if payload.standing_conditions:
            req.standing_conditions = payload.standing_conditions

        store = ObjectStore()
        pol_for_agr = get_active_policy(db, comm.id)
        bs_rules = (pol_for_agr.policy_json.get("benefit_sharing_rules", {}) if pol_for_agr else {})
        agr_terms = {
            "agreement_type": "data_transfer_ownership_and_use",
            "retained_tribal_ownership": True,
            "download_disabled": True,
            "report_results_back_required": True,
            "approved_user_ids": approved_people,
            "standing_conditions": req.standing_conditions,
            "benefit_sharing_clause": {
                "commercial_use_allowed": bs_rules.get("commercial_use_allowed", False),
                "bioprospecting_prohibited": bs_rules.get("bioprospecting_prohibited", True),
                "dsi_obligations_enabled": bs_rules.get("dsi_obligations_enabled", True),
                "required_tier": bs_rules.get("required_tier", "non_monetary_capacity"),
            },
        }
        agr_uri = store.put_bytes(
            ObjectStore.build_community_key(comm.slug, "agreements", f"agr_use_{req.id}.json"),
            json.dumps(agr_terms, indent=2).encode("utf-8"),
            "application/json",
        )
        agr = Agreement(
            community_id=comm.id,
            agreement_type="data_transfer_ownership_and_use",
            title=f"Data Transfer, Ownership & Use Agreement — {req.project_title}",
            status="executed",
            counterparty_name=f"{req.requester_organization} ({req.research_group_name})",
            research_group_name=req.research_group_name,
            approved_user_ids=approved_people,
            dataset_ids=req.dataset_ids,
            terms_json=agr_terms,
            storage_key=agr_uri,
            signed_by_community=actor.display_name,
            signed_by_counterparty=req.requester_name,
            valid_until=datetime.now(timezone.utc) + timedelta(days=req.requested_duration_days),
        )
        db.add(agr)
        db.flush()

        req.agreement_id = agr.id
        req.status = "workspace_active"
        req.current_gate = "ACTIVE_WORKSPACE"

        ws = SecuredWorkspace(
            request_id=req.id,
            community_id=comm.id,
            agreement_id=agr.id,
            workspace_name=f"{req.research_group_name} — {req.project_title}",
            research_group_name=req.research_group_name,
            dataset_ids=req.dataset_ids,
            approved_user_ids=approved_people,
            download_disabled=True,
            status="active",
        )
        db.add(ws)

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type=f"GATE2_REVIEW_{body.upper()}_{payload.decision.upper()}",
        target_objects={
            "request_id": req.id,
            "status": req.status,
            "approved_team_user_ids": req.approved_team_user_ids,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.notes,
    )
    db.commit()
    return {"request": _serialize_request(db, req), "ledger_entry_hash": entry.entry_hash}


@router.post("/api/requests/{request_id}/report-results")
def submit_results_report_back(
    request_id: str,
    payload: ResultsReportBackPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    req = db.get(ResearchRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")
    if actor.user_id not in (req.approved_team_user_ids or []):
        raise HTTPException(status_code=403, detail="Only approved workspace researchers may submit project results.")

    existing = list(req.results_reports or [])
    report_obj = {
        "submitted_at_utc": datetime.now(timezone.utc).isoformat(),
        "submitted_by": actor.display_name,
        "summary_title": payload.summary_title,
        "findings_plain_language": payload.findings_plain_language,
        "community_benefit_outcomes": payload.community_benefit_outcomes,
    }
    existing.append(report_obj)
    req.results_reports = existing

    pol = get_active_policy(db, req.community_id)
    entry = append_ledger_entry(
        db,
        community_id=req.community_id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="RESEARCHER_RESULTS_REPORTED_BACK",
        target_objects={"request_id": req.id, "summary_title": payload.summary_title},
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.findings_plain_language,
    )
    db.commit()
    return {"request": _serialize_request(db, req), "ledger_entry_hash": entry.entry_hash}


@router.get("/api/workspaces")
def list_workspaces(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    all_ws = list(db.scalars(select(SecuredWorkspace).order_by(SecuredWorkspace.created_at.desc())).all())
    if {"data_steward", "tribal_decision_maker", "program_coordinator", "dauc_member"} & set(actor.roles):
        visible = all_ws
    else:
        visible = [
            w
            for w in all_ws
            if actor.user_id in (w.approved_user_ids or [])
            or (actor.research_group and w.research_group_name == actor.research_group)
        ]
    return {
        "workspaces": [
            {
                "id": w.id,
                "request_id": w.request_id,
                "community_id": w.community_id,
                "agreement_id": w.agreement_id,
                "workspace_name": w.workspace_name,
                "research_group_name": w.research_group_name,
                "dataset_ids": w.dataset_ids,
                "approved_user_ids": w.approved_user_ids,
                "current_actor_is_approved_person": actor.user_id in (w.approved_user_ids or []),
                "download_disabled": w.download_disabled,
                "preloaded_tools": w.preloaded_tools,
                "status": w.status,
            }
            for w in visible
        ]
    }


@router.get("/api/workspaces/{workspace_id}/analyze")
def run_secured_workspace_analysis(
    workspace_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    """
    Mirrors D4I Fig. 2 Virtual Analytic Workspace:
    Evaluates per-person access via active Agreement + Policy Engine.
    Unapproved group colleagues (e.g., Evan in Group A) are DENIED and logged!
    Approved persons receive in-workspace ecological analysis views with raw download disabled.
    """
    ws = db.get(SecuredWorkspace, workspace_id)
    if ws is None:
        raise HTTPException(status_code=404, detail="Secured Workspace not found.")
    comm = db.get(Community, ws.community_id)
    assert comm is not None
    pol = get_active_policy(db, comm.id)
    agr = db.get(Agreement, ws.agreement_id)

    actor_cert = db.scalar(
        select(CulturalCertification)
        .where(
            CulturalCertification.community_id == comm.id,
            CulturalCertification.subject_id == actor.user_id,
        )
        .order_by(CulturalCertification.issued_at.desc())
        .limit(1)
    )

    dataset_views = []
    for did in ws.dataset_ids or []:
        ds = db.get(Dataset, did)
        if ds is None:
            continue

        pending_reconsent = db.scalar(
            select(ReconsentEvent)
            .where(
                ReconsentEvent.community_id == comm.id,
                ReconsentEvent.status == "pending_reconsent",
                or_(
                    ReconsentEvent.workspace_id == ws.id,
                    ReconsentEvent.request_id == ws.request_id,
                    ReconsentEvent.dataset_id == ds.id,
                ),
            )
            .limit(1)
        )
        unapproved_tcs = list(
            db.scalars(
                select(TerritoryCoConsent).where(
                    TerritoryCoConsent.dataset_id == ds.id,
                    TerritoryCoConsent.status != "approved",
                )
            ).all()
        )
        unapproved_territory_names = [tc.territory_name for tc in unapproved_tcs]

        decision = evaluate_dataset_read(
            actor=actor,
            community=comm,
            dataset=ds,
            policy=pol,
            workspace=ws,
            agreement=agr,
            attempt_raw_download=False,
            certification=actor_cert,
            enforce_certification=True,
            has_pending_reconsent=pending_reconsent is not None,
            unapproved_territory_names=unapproved_territory_names,
        )
        if not decision.allowed:
            append_ledger_entry(
                db,
                community_id=comm.id,
                actor_id=actor.user_id,
                actor_name=actor.display_name,
                actor_role=",".join(actor.roles),
                action_type="WORKSPACE_ACCESS_DENIED",
                target_objects={"workspace_id": ws.id, "dataset_id": ds.id},
                policy_version_id=decision.policy_version_id,
                rationale=decision.reason,
            )
            db.commit()
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=decision.reason)

        samples = list(db.scalars(select(Sample).where(Sample.dataset_id == ds.id)).all())
        detections = list(db.scalars(select(Detection).where(Detection.dataset_id == ds.id)).all())
        sample_map = {s.id: s for s in samples}

        # Filter out per-sample 'closed' overrides (e.g., FW-S07 sacred pool)
        permitted_samples = {
            s.id: s for s in samples if (s.consent_tier_override or ds.default_consent_tier) != "closed"
        }

        taxa_reads: dict[str, dict] = defaultdict(lambda: {"reads": 0, "samples_detected": 0, "vernacular": ""})
        habitat_matrix: dict[str, set[str]] = defaultdict(set)
        for det in detections:
            if det.sample_id not in permitted_samples:
                continue
            if det.human_dna_detected or (det.scientific_name or "").strip().lower() == "homo sapiens":
                continue
            s = sample_map[det.sample_id]
            taxa_reads[det.scientific_name]["reads"] += det.read_count
            taxa_reads[det.scientific_name]["samples_detected"] += 1
            taxa_reads[det.scientific_name]["vernacular"] = det.vernacular_name
            habitat_matrix[s.habitat].add(det.scientific_name)

        coarsened_stations = []
        if decision.view_form == "sample_and_detection_tables":
            assert pol is not None
            for s in permitted_samples.values():
                sp = apply_spatial_precision(
                    sample=s, community=comm, dataset=ds, policy_json=pol.policy_json, context="workspace"
                )
                coarsened_stations.append(
                    {
                        "samp_name": s.samp_name,
                        "event_date": s.event_date,
                        "habitat": s.habitat,
                        "decimalLatitude": sp["decimalLatitude"],
                        "decimalLongitude": sp["decimalLongitude"],
                        "applied_precision": sp["applied_precision"],
                    }
                )

        dataset_views.append(
            {
                "dataset_id": ds.id,
                "title": ds.title,
                "effective_tier": decision.effective_tier,
                "view_form": decision.view_form,
                "workspace_location_precision": decision.location_precision,
                "permitted_sample_count": len(permitted_samples),
                "withheld_closed_sample_count": len(samples) - len(permitted_samples),
                "taxonomic_summary": [
                    {
                        "scientific_name": k,
                        "vernacular_name": v["vernacular"],
                        "total_reads": v["reads"],
                        "samples_detected": v["samples_detected"],
                    }
                    for k, v in sorted(taxa_reads.items(), key=lambda x: x[1]["reads"], reverse=True)
                ],
                "habitat_richness": [
                    {"habitat": hab, "species_richness": len(spp), "species": sorted(spp)}
                    for hab, spp in sorted(habitat_matrix.items())
                ],
                "coarsened_stations": coarsened_stations,
            }
        )

    pol_ver = f"v{pol.version}" if pol else "v0"
    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="WORKSPACE_ANALYSIS_VIEWED",
        target_objects={"workspace_id": ws.id, "dataset_ids": ws.dataset_ids},
        policy_version_id=pol_ver,
        rationale=f"Authorized per-person workspace session for {actor.username} (download disabled).",
    )
    db.commit()

    return {
        "workspace": {
            "id": ws.id,
            "workspace_name": ws.workspace_name,
            "download_disabled": True,
            "notice": "Raw eDNA downloads are disabled. Any summary table or chart must pass Gate 3 Research Product review before leaving this workspace.",
        },
        "datasets": dataset_views,
    }


@router.get("/api/products")
def list_gate3_product_requests(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    rows = list(db.scalars(select(ResearchProductRequest).order_by(ResearchProductRequest.created_at.desc())).all())
    out = []
    for p in rows:
        revs = list(
            db.scalars(
                select(GateReviewRecord)
                .where(GateReviewRecord.product_request_id == p.id)
                .order_by(GateReviewRecord.created_at.asc())
            ).all()
        )
        out.append(
            {
                "id": p.id,
                "community_id": p.community_id,
                "workspace_id": p.workspace_id,
                "dataset_id": p.dataset_id,
                "requested_by_name": p.requested_by_name,
                "initiated_by_community": p.initiated_by_community,
                "product_type": p.product_type,
                "title": p.title,
                "product_overview": p.product_overview,
                "product_payload_preview": p.product_payload_preview,
                "status": p.status,
                "commercialization_disclosure": p.commercialization_disclosure,
                "benefit_sharing_tier": p.benefit_sharing_tier,
                "dsi_sequence_derived": p.dsi_sequence_derived,
                "release_id": p.release_id,
                "created_at": p.created_at.isoformat(),
                "reviews": [
                    {
                        "governance_body_code": r.governance_body_code,
                        "reviewer_name": r.reviewer_name,
                        "decision": r.decision,
                        "notes": r.notes,
                        "created_at": r.created_at.isoformat(),
                    }
                    for r in revs
                ],
            }
        )
    return {"product_requests": out}


@router.post("/api/products/gate3")
def create_gate3_product_request(
    payload: Gate3ProductRequestCreate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    """
    Gate 3 Research Product Request:
      - Researchers inside an active workspace can request export of summary tables/charts.
      - OBIS / GBIF Darwin Core Archive releases (`obis_dwca_release`, `gbif_dwca_release`,
        `obis_and_gbif_dwca_release`) can ONLY be initiated by the governing community!
    """
    comm = db.get(Community, payload.community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    pol = get_active_policy(db, comm.id)
    assert pol is not None

    is_biodiv_publish = payload.product_type in {
        "obis_dwca_release",
        "gbif_dwca_release",
        "obis_and_gbif_dwca_release",
    }
    by_community = is_community_steward_or_leader(actor, comm.id)

    if is_biodiv_publish and not by_community:
        append_ledger_entry(
            db,
            community_id=comm.id,
            actor_id=actor.user_id,
            actor_name=actor.display_name,
            actor_role=",".join(actor.roles),
            action_type="OBIS_GBIF_INITIATION_DENIED",
            target_objects={"dataset_id": payload.dataset_id, "product_type": payload.product_type},
            policy_version_id=f"v{pol.version}",
            rationale="Only the governing community may initiate an OBIS or GBIF biodiversity release.",
        )
        db.commit()
        raise HTTPException(
            status_code=403,
            detail="Denied: Publishing to OBIS or GBIF can only be initiated by the governing community.",
        )

    effective_disclosure = (
        payload.commercialization_disclosure
        if payload.commercialization_disclosure is not None
        else ("non_commercial_only" if by_community else None)
    )
    effective_tier = payload.benefit_sharing_tier or pol.policy_json.get("benefit_sharing_rules", {}).get(
        "required_tier", "non_monetary_capacity"
    )
    bs_decision = evaluate_benefit_sharing_gate(
        policy=pol,
        gate="GATE_3",
        commercial_use_intended=payload.commercial_use_intended,
        dsi_sequence_derived=payload.dsi_sequence_derived,
        benefit_sharing_tier=effective_tier,
        commercialization_disclosure=effective_disclosure,
        is_community_initiated=by_community,
    )
    if not bs_decision.allowed:
        append_ledger_entry(
            db,
            community_id=comm.id,
            actor_id=actor.user_id,
            actor_name=actor.display_name,
            actor_role=",".join(actor.roles),
            action_type="BENEFIT_SHARING_POLICY_DENIED",
            target_objects={
                "dataset_id": payload.dataset_id,
                "workspace_id": payload.workspace_id,
                "gate": "GATE_3",
                "product_type": payload.product_type,
                "commercialization_disclosure": effective_disclosure,
                "commercial_use_intended": payload.commercial_use_intended,
                "dsi_sequence_derived": payload.dsi_sequence_derived,
            },
            policy_version_id=bs_decision.policy_version_id,
            rationale=bs_decision.reason,
        )
        db.commit()
        raise HTTPException(status_code=403, detail=bs_decision.reason)

    preview: dict = {"product_type": payload.product_type}
    if is_biodiv_publish:
        if not payload.dataset_id:
            raise HTTPException(status_code=400, detail="dataset_id is required for OBIS/GBIF product release.")
        ds = db.get(Dataset, payload.dataset_id)
        if ds is None or ds.community_id != comm.id:
            raise HTTPException(status_code=404, detail="Dataset not found.")
        tier_rule = pol.policy_json.get("tiers", {}).get(ds.default_consent_tier, {})
        if not tier_rule.get("allow_obis_gbif_publish", False) or comm.participation_mode == "storage_only":
            append_ledger_entry(
                db,
                community_id=comm.id,
                actor_id=actor.user_id,
                actor_name=actor.display_name,
                actor_role=",".join(actor.roles),
                action_type="OBIS_GBIF_INITIATION_DENIED",
                target_objects={"dataset_id": ds.id, "tier": ds.default_consent_tier},
                policy_version_id=f"v{pol.version}",
                rationale=f"Consent tier '{ds.default_consent_tier}' or mode '{comm.participation_mode}' forbids OBIS/GBIF export.",
            )
            db.commit()
            raise HTTPException(
                status_code=403,
                detail=f"Consent tier '{ds.default_consent_tier}' (or mode '{comm.participation_mode}') does not permit OBIS/GBIF publishing.",
            )

        samples = list(db.scalars(select(Sample).where(Sample.dataset_id == ds.id)).all())
        detections = list(db.scalars(select(Detection).where(Detection.dataset_id == ds.id)).all())
        portal = (
            "OBIS"
            if payload.product_type == "obis_dwca_release"
            else "GBIF"
            if payload.product_type == "gbif_dwca_release"
            else "OBIS_AND_GBIF"
        )
        candidate = build_darwin_core_archive(
            community=comm,
            dataset=ds,
            samples=samples,
            detections=detections,
            policy=pol,
            target_portal=portal,
        )
        preview = {
            "target_portal": portal,
            "applied_tier": candidate["applied_tier"],
            "applied_precision": candidate["applied_precision"],
            "exported_record_count": candidate["exported_record_count"],
            "excluded_sensitive_count": candidate["excluded_sensitive_count"],
            "excluded_human_dna_count": candidate["excluded_human_dna_count"],
            "redacted_haplotype_count": candidate["redacted_haplotype_count"],
            "candidate_sha256": candidate["payload_sha256"],
            "occurrence_sample_rows": candidate["occurrence_preview"][:2],
        }
    else:
        if not payload.workspace_id:
            raise HTTPException(status_code=400, detail="workspace_id required for researcher output request.")
        ws = db.get(SecuredWorkspace, payload.workspace_id)
        if ws is None or actor.user_id not in (ws.approved_user_ids or []):
            raise HTTPException(status_code=403, detail="Only approved workspace members can submit Gate 3 outputs.")
        preview = {"workspace_id": ws.id, "workspace_name": ws.workspace_name}

    prod = ResearchProductRequest(
        community_id=comm.id,
        workspace_id=payload.workspace_id,
        dataset_id=payload.dataset_id,
        requested_by_user_id=actor.user_id,
        requested_by_name=actor.display_name,
        initiated_by_community=by_community,
        product_type=payload.product_type,
        title=payload.title,
        product_overview=payload.product_overview,
        product_payload_preview=preview,
        status="pending_dauc",
        commercialization_disclosure=effective_disclosure or "",
        benefit_sharing_tier=effective_tier,
        dsi_sequence_derived=payload.dsi_sequence_derived,
    )
    db.add(prod)
    db.flush()

    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="GATE3_PRODUCT_REQUEST_SUBMITTED",
        target_objects={"product_request_id": prod.id, "product_type": prod.product_type},
        policy_version_id=f"v{pol.version}",
        rationale=prod.title,
    )
    db.commit()
    return {"product_request_id": prod.id, "status": prod.status, "preview": preview, "ledger_entry_hash": entry.entry_hash}


@router.post("/api/products/{product_id}/gate3-review")
def review_gate3_product_request(
    product_id: str,
    payload: GateReviewPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    prod = db.get(ResearchProductRequest, product_id)
    if prod is None:
        raise HTTPException(status_code=404, detail="Product request not found.")
    comm = db.get(Community, prod.community_id)
    assert comm is not None
    pol = get_active_policy(db, comm.id)
    assert pol is not None

    body = payload.governance_body_code
    if body == "data_access_and_use_committee" and "dauc_member" not in actor.roles:
        raise HTTPException(status_code=403, detail="Requires Data Access and Use Committee voting role.")
    if body == "governing_tribal_nation" and not is_community_steward_or_leader(actor, comm.id):
        raise HTTPException(status_code=403, detail="Requires governing Tribal Nation authority.")

    db.add(
        GateReviewRecord(
            community_id=comm.id,
            product_request_id=prod.id,
            gate="GATE_3",
            governance_body_code=body,
            reviewer_user_id=actor.user_id,
            reviewer_name=actor.display_name,
            decision=payload.decision,
            notes=payload.notes,
        )
    )

    release_info = None
    if payload.decision == "denied":
        prod.status = "denied"
        prod.decided_at = datetime.now(timezone.utc)
    elif body == "data_access_and_use_committee" and payload.decision in {"recommended_approval", "approved"}:
        prod.status = "pending_tribal_decision"
    elif body == "governing_tribal_nation" and payload.decision == "approved":
        dauc_rev = db.scalar(
            select(GateReviewRecord).where(
                GateReviewRecord.product_request_id == prod.id,
                GateReviewRecord.gate == "GATE_3",
                GateReviewRecord.governance_body_code == "data_access_and_use_committee",
                GateReviewRecord.decision.in_(["recommended_approval", "approved"]),
            )
        )
        if dauc_rev is None:
            raise HTTPException(
                status_code=400,
                detail="Gate 3 requires Data Access and Use Committee review prior to final Tribal Nation approval.",
            )

        prod.status = "approved"
        prod.decided_at = datetime.now(timezone.utc)

        if prod.product_type in {"obis_dwca_release", "gbif_dwca_release", "obis_and_gbif_dwca_release"}:
            assert prod.dataset_id is not None
            ds = db.get(Dataset, prod.dataset_id)
            assert ds is not None
            pub_check = evaluate_obis_gbif_publish(
                community=comm, dataset=ds, policy=pol, product_request=prod
            )
            if not pub_check.allowed:
                raise HTTPException(status_code=403, detail=pub_check.reason)

            portal = (
                "OBIS"
                if prod.product_type == "obis_dwca_release"
                else "GBIF"
                if prod.product_type == "gbif_dwca_release"
                else "OBIS_AND_GBIF"
            )
            samples = list(db.scalars(select(Sample).where(Sample.dataset_id == ds.id)).all())
            detections = list(db.scalars(select(Detection).where(Detection.dataset_id == ds.id)).all())
            dwca = build_darwin_core_archive(
                community=comm,
                dataset=ds,
                samples=samples,
                detections=detections,
                policy=pol,
                target_portal=portal,
            )
            store = ObjectStore()
            rkey = ObjectStore.build_community_key(
                comm.slug, "releases", f"{ds.project_id}_{portal}_{dwca['payload_sha256'][:10]}.zip"
            )
            ruri = store.put_bytes(rkey, dwca["archive_bytes"], "application/zip")

            settings = get_settings()
            net_status = "live_pushed" if settings.obis_gbif_network_publish_enabled else "stubbed_archive_ready"

            pub_ledger = append_ledger_entry(
                db,
                community_id=comm.id,
                actor_id=actor.user_id,
                actor_name=actor.display_name,
                actor_role=",".join(actor.roles),
                action_type="DWCA_PUBLISHED_OBIS_GBIF",
                target_objects={
                    "dataset_id": ds.id,
                    "product_request_id": prod.id,
                    "target_portal": portal,
                    "payload_sha256": dwca["payload_sha256"],
                    "exported_record_count": dwca["exported_record_count"],
                    "excluded_sensitive_count": dwca["excluded_sensitive_count"],
                    "excluded_human_dna_count": dwca["excluded_human_dna_count"],
                    "redacted_haplotype_count": dwca["redacted_haplotype_count"],
                    "applied_precision": dwca["applied_precision"],
                },
                policy_version_id=f"v{pol.version}",
                rationale=payload.notes,
            )

            rel = PublishedRelease(
                community_id=comm.id,
                dataset_id=ds.id,
                product_request_id=prod.id,
                target_portal=portal,
                applied_tier=dwca["applied_tier"],
                applied_precision=dwca["applied_precision"],
                exported_record_count=dwca["exported_record_count"],
                excluded_sensitive_count=dwca["excluded_sensitive_count"],
                exported_occurrence_ids=dwca["exported_occurrence_ids"],
                storage_key=ruri,
                payload_sha256=dwca["payload_sha256"],
                network_publish_status=net_status,
                external_tracking_ids={
                    "portal": portal,
                    "stub_mode": not settings.obis_gbif_network_publish_enabled,
                },
                status="published",
                ledger_entry_hash=pub_ledger.entry_hash,
            )
            db.add(rel)
            db.flush()
            prod.release_id = rel.id
            release_info = {
                "release_id": rel.id,
                "payload_sha256": rel.payload_sha256,
                "exported_record_count": rel.exported_record_count,
                "excluded_sensitive_count": rel.excluded_sensitive_count,
            }
            db.commit()
            return {
                "product_request_id": prod.id,
                "status": prod.status,
                "release": release_info,
                "ledger_entry_hash": pub_ledger.entry_hash,
            }

    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type=f"GATE3_REVIEW_{body.upper()}_{payload.decision.upper()}",
        target_objects={"product_request_id": prod.id, "status": prod.status},
        policy_version_id=f"v{pol.version}",
        rationale=payload.notes,
    )
    db.commit()
    return {"product_request_id": prod.id, "status": prod.status, "ledger_entry_hash": entry.entry_hash}


@router.get("/api/releases/{release_id}/download-dwca")
def download_published_dwca(
    release_id: str,
    db: Session = Depends(get_db),
):
    rel = db.get(PublishedRelease, release_id)
    if rel is None:
        raise HTTPException(status_code=404, detail="Release not found.")
    if rel.status != "published":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail=f"Release '{rel.id}' has been revoked by the governing community; see Takedown Manifest.",
        )
    store = ObjectStore()
    archive_bytes = store.get_bytes(rel.storage_key)
    return Response(
        content=archive_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="sovereign_dwca_{rel.target_portal}_{rel.payload_sha256[:8]}.zip"'
        },
    )


@router.post("/api/datasets/{dataset_id}/revoke")
def revoke_dataset_endpoint(
    dataset_id: str,
    payload: RevocationPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    comm = db.get(Community, ds.community_id)
    assert comm is not None
    if not is_community_steward_or_leader(actor, comm.id):
        raise HTTPException(status_code=403, detail="Only the governing community may revoke dataset access.")

    res = revoke_dataset_or_tier(
        db,
        community=comm,
        dataset=ds,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        reason=payload.reason,
        new_consent_tier=payload.new_consent_tier or "closed",
    )
    db.commit()
    return res


@router.post("/api/requests/{request_id}/revoke")
def revoke_request_endpoint(
    request_id: str,
    payload: RevocationPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    req = db.get(ResearchRequest, request_id)
    if req is None:
        raise HTTPException(status_code=404, detail="Request not found.")
    comm = db.get(Community, req.community_id)
    assert comm is not None
    if not is_community_steward_or_leader(actor, comm.id):
        raise HTTPException(status_code=403, detail="Only the governing community may revoke research access.")

    res = revoke_research_request_and_workspace(
        db,
        community=comm,
        research_request=req,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        reason=payload.reason,
    )
    db.commit()
    return res
