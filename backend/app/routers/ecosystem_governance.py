from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import require_actor
from app.database import get_db
from app.models import (
    BenefitSharingObligation,
    Community,
    CulturalCertification,
    Dataset,
    Detection,
    ReconsentEvent,
    ReferenceLibrary,
    ReferenceSequence,
    ResearchRequest,
    SecuredWorkspace,
    TerritoryCoConsent,
)
from app.schemas import (
    ActorContext,
    BenefitSharingObligationCreate,
    BenefitSharingStatusUpdatePayload,
    CulturalCertificationCreate,
    DecertifyPayload,
    InterimGovernanceUpdatePayload,
    ReconsentDecisionPayload,
    ReconsentEventCreate,
    ReferenceLibraryRevokePayload,
    TerritoryCoConsentCreate,
    TerritoryCoConsentDecisionPayload,
)
from app.services.ledger import append_ledger_entry
from app.services.policy_engine import (
    evaluate_reference_library_access,
    get_active_policy,
    is_community_steward_or_leader,
)
from app.services.revocation import decertify_actor_and_revoke_access

router = APIRouter(prefix="/api/ecosystem", tags=["ecosystem_governance"])

VALID_SUBJECT_TYPES = {"researcher", "data_generator", "institution", "project"}
VALID_CERT_STATUSES = {"active", "suspended", "decertified", "expired"}
VALID_TRIGGER_TYPES = {
    "new_research_question",
    "steward_turnover",
    "researcher_turnover",
    "agreement_renewal",
}


def _require_steward(actor: ActorContext, community_id: str) -> None:
    if not is_community_steward_or_leader(actor, community_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a Data Steward or Tribal Decision Maker of the governing community may perform this action.",
        )


def _serialize_certification(cert: CulturalCertification) -> dict:
    return {
        "id": cert.id,
        "community_id": cert.community_id,
        "subject_type": cert.subject_type,
        "subject_id": cert.subject_id,
        "subject_name": cert.subject_name,
        "organization": cert.organization,
        "issuing_body": cert.issuing_body,
        "competencies_verified": cert.competencies_verified or [],
        "competency_count": len(cert.competencies_verified or []),
        "status": cert.status,
        "revocation_reason": cert.revocation_reason,
        "issued_at": cert.issued_at.isoformat() if cert.issued_at else None,
        "expires_at": cert.expires_at.isoformat() if cert.expires_at else None,
    }


def _serialize_reconsent(ev: ReconsentEvent) -> dict:
    return {
        "id": ev.id,
        "community_id": ev.community_id,
        "workspace_id": ev.workspace_id,
        "request_id": ev.request_id,
        "dataset_id": ev.dataset_id,
        "trigger_type": ev.trigger_type,
        "status": ev.status,
        "summary": ev.summary,
        "triggered_by_user_id": ev.triggered_by_user_id,
        "triggered_by_name": ev.triggered_by_name,
        "decided_by_name": ev.decided_by_name,
        "decision_notes": ev.decision_notes,
        "created_at": ev.created_at.isoformat() if ev.created_at else None,
        "decided_at": ev.decided_at.isoformat() if ev.decided_at else None,
    }


def _serialize_coconsent(tc: TerritoryCoConsent) -> dict:
    return {
        "id": tc.id,
        "community_id": tc.community_id,
        "dataset_id": tc.dataset_id,
        "territory_name": tc.territory_name,
        "authority_name": tc.authority_name,
        "status": tc.status,
        "is_interim_delegation": tc.is_interim_delegation,
        "notes": tc.notes,
        "decided_by_name": tc.decided_by_name,
        "created_at": tc.created_at.isoformat() if tc.created_at else None,
        "decided_at": tc.decided_at.isoformat() if tc.decided_at else None,
    }


@router.get("/overview")
def get_ecosystem_overview(
    community_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = None
    if community_id:
        comm = db.get(Community, community_id)
    elif actor.community_id:
        comm = db.get(Community, actor.community_id)
    if comm is None:
        comm = db.scalar(select(Community).limit(1))
    if comm is None:
        raise HTTPException(status_code=404, detail="No community configured.")

    pol = get_active_policy(db, comm.id)
    privacy_rules = (pol.policy_json or {}).get("privacy_guard_rules", {}) if pol else {}

    certs = list(
        db.scalars(
            select(CulturalCertification)
            .where(CulturalCertification.community_id == comm.id)
            .order_by(CulturalCertification.issued_at.desc())
        ).all()
    )
    reconsents = list(
        db.scalars(
            select(ReconsentEvent)
            .where(ReconsentEvent.community_id == comm.id)
            .order_by(ReconsentEvent.created_at.desc())
        ).all()
    )
    coconsents = list(
        db.scalars(
            select(TerritoryCoConsent)
            .where(TerritoryCoConsent.community_id == comm.id)
            .order_by(TerritoryCoConsent.created_at.desc())
        ).all()
    )
    ref_libs = list(
        db.scalars(
            select(ReferenceLibrary)
            .where(ReferenceLibrary.community_id == comm.id)
            .order_by(ReferenceLibrary.created_at.desc())
        ).all()
    )

    serialized_libs = []
    for lib in ref_libs:
        seq_count = db.scalar(select(func.count(ReferenceSequence.id)).where(ReferenceSequence.library_id == lib.id)) or 0
        taonga_count = (
            db.scalar(
                select(func.count(ReferenceSequence.id)).where(
                    ReferenceSequence.library_id == lib.id,
                    ReferenceSequence.taonga_species.is_(True),
                )
            )
            or 0
        )
        serialized_libs.append(
            {
                "id": lib.id,
                "community_id": lib.community_id,
                "name": lib.name,
                "description": lib.description,
                "consent_tier": lib.consent_tier,
                "status": lib.status,
                "approved_workspace_ids": lib.approved_workspace_ids or [],
                "tk_bc_labels": lib.tk_bc_labels or [],
                "sequence_count": seq_count,
                "taonga_species_count": taonga_count,
                "created_at": lib.created_at.isoformat() if lib.created_at else None,
            }
        )

    comm_dataset_ids = list(db.scalars(select(Dataset.id).where(Dataset.community_id == comm.id)).all())
    quarantined_human = 0
    pop_gen_sensitive = 0
    if comm_dataset_ids:
        quarantined_human = (
            db.scalar(
                select(func.count(Detection.id)).where(
                    Detection.dataset_id.in_(comm_dataset_ids),
                    Detection.human_dna_detected.is_(True),
                )
            )
            or 0
        )
        pop_gen_sensitive = (
            db.scalar(
                select(func.count(Detection.id)).where(
                    Detection.dataset_id.in_(comm_dataset_ids),
                    Detection.population_genetics_sensitive.is_(True),
                )
            )
            or 0
        )

    return {
        "community_id": comm.id,
        "governance_tier": comm.governance_tier,
        "interim_governance_active": comm.interim_governance_active,
        "interim_governance_body_code": comm.interim_governance_body_code,
        "overlapping_territory_community_ids": comm.overlapping_territory_community_ids or [],
        "certifications": [_serialize_certification(c) for c in certs],
        "reconsent_events": [_serialize_reconsent(e) for e in reconsents],
        "territory_coconsents": [_serialize_coconsent(t) for t in coconsents],
        "reference_libraries": serialized_libs,
        "privacy_guard_summary": {
            "block_human_dna_export": bool(privacy_rules.get("block_human_dna_export", True)),
            "redact_population_level_haplotypes": bool(privacy_rules.get("redact_population_level_haplotypes", True)),
            "quarantined_human_dna_detections": quarantined_human,
            "population_genetics_sensitive_detections": pop_gen_sensitive,
        },
    }


@router.post("/certifications")
def create_cultural_certification(
    payload: CulturalCertificationCreate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.get(Community, payload.community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    _require_steward(actor, comm.id)

    if payload.subject_type not in VALID_SUBJECT_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid subject_type '{payload.subject_type}'.")
    if payload.status not in VALID_CERT_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid status '{payload.status}'.")

    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)
        if payload.expires_in_days is not None
        else None
    )
    cert = CulturalCertification(
        community_id=comm.id,
        subject_type=payload.subject_type,
        subject_id=payload.subject_id,
        subject_name=payload.subject_name,
        organization=payload.organization,
        issuing_body=payload.issuing_body,
        competencies_verified=payload.competencies_verified,
        status=payload.status,
        expires_at=expires_at,
    )
    db.add(cert)
    db.flush()

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="CULTURAL_CERTIFICATION_ISSUED",
        target_objects={
            "certification_id": cert.id,
            "subject_id": cert.subject_id,
            "subject_type": cert.subject_type,
            "competency_count": len(cert.competencies_verified or []),
            "status": cert.status,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=f"Issued cultural competency certification for {cert.subject_name} ({cert.issuing_body}).",
    )
    db.commit()
    return {"certification": _serialize_certification(cert), "ledger_entry_hash": entry.entry_hash}


@router.post("/certifications/{cert_id}/decertify")
def decertify_actor_endpoint(
    cert_id: str,
    payload: DecertifyPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    cert = db.get(CulturalCertification, cert_id)
    if cert is None:
        raise HTTPException(status_code=404, detail="Cultural certification not found.")
    comm = db.get(Community, cert.community_id)
    assert comm is not None
    _require_steward(actor, comm.id)

    res = decertify_actor_and_revoke_access(
        db,
        community=comm,
        certification=cert,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        reason=payload.reason,
    )
    db.commit()
    return res


@router.post("/reconsent")
def create_reconsent_event(
    payload: ReconsentEventCreate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.get(Community, payload.community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")

    allowed_caller = is_community_steward_or_leader(actor, comm.id) or bool(
        {"program_coordinator", "researcher"} & set(actor.roles)
    )
    if not allowed_caller:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only stewards, tribal leaders, program coordinators, or researchers may trigger a re-consent event.",
        )

    if payload.trigger_type not in VALID_TRIGGER_TYPES:
        raise HTTPException(status_code=400, detail=f"Invalid trigger_type '{payload.trigger_type}'.")

    if payload.workspace_id and db.get(SecuredWorkspace, payload.workspace_id) is None:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    if payload.request_id and db.get(ResearchRequest, payload.request_id) is None:
        raise HTTPException(status_code=404, detail="Research request not found.")
    if payload.dataset_id and db.get(Dataset, payload.dataset_id) is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")

    ev = ReconsentEvent(
        community_id=comm.id,
        workspace_id=payload.workspace_id,
        request_id=payload.request_id,
        dataset_id=payload.dataset_id,
        trigger_type=payload.trigger_type,
        status="pending_reconsent",
        summary=payload.summary,
        triggered_by_user_id=actor.user_id,
        triggered_by_name=actor.display_name,
    )
    db.add(ev)
    db.flush()

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="RECONSENT_EVENT_TRIGGERED",
        target_objects={
            "reconsent_event_id": ev.id,
            "trigger_type": ev.trigger_type,
            "workspace_id": ev.workspace_id,
            "request_id": ev.request_id,
            "dataset_id": ev.dataset_id,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=ev.summary,
    )
    db.commit()
    return {"reconsent_event": _serialize_reconsent(ev), "ledger_entry_hash": entry.entry_hash}


@router.post("/reconsent/{event_id}/decide")
def decide_reconsent_event(
    event_id: str,
    payload: ReconsentDecisionPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    ev = db.get(ReconsentEvent, event_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="Re-consent event not found.")
    comm = db.get(Community, ev.community_id)
    assert comm is not None
    _require_steward(actor, comm.id)

    if payload.decision not in {"approved", "denied"}:
        raise HTTPException(status_code=400, detail="Decision must be 'approved' or 'denied'.")

    ev.status = payload.decision
    ev.decided_by_name = actor.display_name
    ev.decision_notes = payload.notes
    ev.decided_at = datetime.now(timezone.utc)

    revoked_workspace_id = None
    if payload.decision == "denied" and ev.workspace_id:
        ws = db.get(SecuredWorkspace, ev.workspace_id)
        if ws is not None:
            ws.status = "revoked"
            revoked_workspace_id = ws.id

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type=f"RECONSENT_EVENT_{payload.decision.upper()}",
        target_objects={
            "reconsent_event_id": ev.id,
            "trigger_type": ev.trigger_type,
            "workspace_id": ev.workspace_id,
            "revoked_workspace_id": revoked_workspace_id,
            "decision": payload.decision,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.notes,
    )
    db.commit()
    return {
        "reconsent_event": _serialize_reconsent(ev),
        "revoked_workspace_id": revoked_workspace_id,
        "ledger_entry_hash": entry.entry_hash,
    }


@router.post("/territories/coconsent")
def create_territory_coconsent(
    payload: TerritoryCoConsentCreate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.get(Community, payload.community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    _require_steward(actor, comm.id)

    ds = db.get(Dataset, payload.dataset_id)
    if ds is None or ds.community_id != comm.id:
        raise HTTPException(status_code=404, detail="Dataset not found in community.")
    if payload.status not in {"pending", "approved", "denied"}:
        raise HTTPException(status_code=400, detail="Status must be 'pending', 'approved', or 'denied'.")

    tc = TerritoryCoConsent(
        community_id=comm.id,
        dataset_id=ds.id,
        territory_name=payload.territory_name,
        authority_name=payload.authority_name,
        status=payload.status,
        is_interim_delegation=payload.is_interim_delegation,
        notes=payload.notes,
        decided_by_name=actor.display_name if payload.status != "pending" else None,
        decided_at=datetime.now(timezone.utc) if payload.status != "pending" else None,
    )
    db.add(tc)
    db.flush()

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="TERRITORY_COCONSENT_REGISTERED",
        target_objects={
            "coconsent_id": tc.id,
            "dataset_id": ds.id,
            "territory_name": tc.territory_name,
            "authority_name": tc.authority_name,
            "status": tc.status,
            "is_interim_delegation": tc.is_interim_delegation,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=tc.notes or f"Registered overlapping territory co-consent for {tc.territory_name}.",
    )
    db.commit()
    return {"territory_coconsent": _serialize_coconsent(tc), "ledger_entry_hash": entry.entry_hash}


@router.post("/territories/coconsent/{coconsent_id}/decide")
def decide_territory_coconsent(
    coconsent_id: str,
    payload: TerritoryCoConsentDecisionPayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    tc = db.get(TerritoryCoConsent, coconsent_id)
    if tc is None:
        raise HTTPException(status_code=404, detail="Territory co-consent record not found.")
    comm = db.get(Community, tc.community_id)
    assert comm is not None
    _require_steward(actor, comm.id)

    if payload.status not in {"approved", "denied"}:
        raise HTTPException(status_code=400, detail="Status must be 'approved' or 'denied'.")

    tc.status = payload.status
    tc.is_interim_delegation = payload.is_interim_delegation
    tc.notes = payload.notes
    tc.decided_by_name = actor.display_name
    tc.decided_at = datetime.now(timezone.utc)

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type=f"TERRITORY_COCONSENT_{payload.status.upper()}",
        target_objects={
            "coconsent_id": tc.id,
            "dataset_id": tc.dataset_id,
            "territory_name": tc.territory_name,
            "status": tc.status,
            "is_interim_delegation": tc.is_interim_delegation,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.notes,
    )
    db.commit()
    return {"territory_coconsent": _serialize_coconsent(tc), "ledger_entry_hash": entry.entry_hash}


@router.post("/communities/{community_id}/interim-governance")
def update_interim_governance(
    community_id: str,
    payload: InterimGovernanceUpdatePayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.get(Community, community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    _require_steward(actor, comm.id)

    comm.interim_governance_active = payload.interim_governance_active
    comm.interim_governance_body_code = (
        payload.interim_governance_body_code if payload.interim_governance_active else None
    )

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="INTERIM_GOVERNANCE_UPDATED",
        target_objects={
            "community_id": comm.id,
            "interim_governance_active": comm.interim_governance_active,
            "interim_governance_body_code": comm.interim_governance_body_code,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.reason,
    )
    db.commit()
    return {
        "community_id": comm.id,
        "governance_tier": comm.governance_tier,
        "interim_governance_active": comm.interim_governance_active,
        "interim_governance_body_code": comm.interim_governance_body_code,
        "ledger_entry_hash": entry.entry_hash,
    }


@router.get("/reference-libraries/{library_id}/sequences")
def read_reference_library_sequences(
    library_id: str,
    workspace_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    lib = db.get(ReferenceLibrary, library_id)
    if lib is None:
        raise HTTPException(status_code=404, detail="Reference library not found.")
    comm = db.get(Community, lib.community_id)
    assert comm is not None
    pol = get_active_policy(db, comm.id)

    ws = db.get(SecuredWorkspace, workspace_id) if workspace_id else None
    cert = db.scalar(
        select(CulturalCertification)
        .where(
            CulturalCertification.community_id == comm.id,
            CulturalCertification.subject_id == actor.user_id,
        )
        .order_by(CulturalCertification.issued_at.desc())
        .limit(1)
    )

    decision = evaluate_reference_library_access(
        actor=actor,
        community=comm,
        library=lib,
        policy=pol,
        workspace=ws,
        certification=cert,
    )
    if not decision.allowed:
        append_ledger_entry(
            db,
            community_id=comm.id,
            actor_id=actor.user_id,
            actor_name=actor.display_name,
            actor_role=",".join(actor.roles),
            action_type="REFERENCE_LIBRARY_ACCESS_DENIED",
            target_objects={"library_id": lib.id, "workspace_id": workspace_id},
            policy_version_id=decision.policy_version_id,
            rationale=decision.reason,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=decision.reason)

    seqs = list(
        db.scalars(
            select(ReferenceSequence)
            .where(ReferenceSequence.library_id == lib.id)
            .order_by(ReferenceSequence.accession_code.asc())
        ).all()
    )
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="REFERENCE_LIBRARY_ACCESSED",
        target_objects={
            "library_id": lib.id,
            "workspace_id": workspace_id,
            "sequence_count": len(seqs),
        },
        policy_version_id=decision.policy_version_id,
        rationale=decision.reason,
    )
    db.commit()
    return {
        "library": {
            "id": lib.id,
            "name": lib.name,
            "description": lib.description,
            "consent_tier": lib.consent_tier,
            "status": lib.status,
            "tk_bc_labels": lib.tk_bc_labels or [],
            "view_form": decision.view_form,
            "raw_download_allowed": decision.raw_download_allowed,
        },
        "sequences": [
            {
                "id": s.id,
                "accession_code": s.accession_code,
                "scientific_name": s.scientific_name,
                "vernacular_name": s.vernacular_name,
                "target_gene": s.target_gene,
                "dna_sequence": s.dna_sequence,
                "taonga_species": s.taonga_species,
                "provenance_territory": s.provenance_territory,
            }
            for s in seqs
        ],
        "ledger_entry_hash": entry.entry_hash,
    }


@router.post("/reference-libraries/{library_id}/revoke")
def revoke_reference_library(
    library_id: str,
    payload: ReferenceLibraryRevokePayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    lib = db.get(ReferenceLibrary, library_id)
    if lib is None:
        raise HTTPException(status_code=404, detail="Reference library not found.")
    comm = db.get(Community, lib.community_id)
    assert comm is not None
    _require_steward(actor, comm.id)

    previous_workspaces = list(lib.approved_workspace_ids or [])
    lib.status = "revoked"
    lib.approved_workspace_ids = []

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="REFERENCE_LIBRARY_REVOKED",
        target_objects={
            "library_id": lib.id,
            "library_name": lib.name,
            "revoked_workspace_ids": previous_workspaces,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.reason,
    )
    db.commit()
    return {
        "library_id": lib.id,
        "status": lib.status,
        "approved_workspace_ids": lib.approved_workspace_ids,
        "revoked_workspace_ids": previous_workspaces,
        "ledger_entry_hash": entry.entry_hash,
    }


VALID_OBLIGATION_TIERS = {"non_monetary_capacity", "milestone_and_royalty"}
VALID_FULFILLMENT_STATUSES = {"pledged", "in_progress", "fulfilled", "waived", "breached"}


def _serialize_benefit_obligation(ob: BenefitSharingObligation) -> dict:
    return {
        "id": ob.id,
        "community_id": ob.community_id,
        "request_id": ob.request_id,
        "agreement_id": ob.agreement_id,
        "product_request_id": ob.product_request_id,
        "dataset_id": ob.dataset_id,
        "obligation_tier": ob.obligation_tier,
        "commercial_use_declared": ob.commercial_use_declared,
        "dsi_derived": ob.dsi_derived,
        "description": ob.description,
        "monetary_terms_summary": ob.monetary_terms_summary,
        "fulfillment_status": ob.fulfillment_status,
        "fulfillment_evidence": ob.fulfillment_evidence,
        "created_by_user_id": ob.created_by_user_id,
        "created_by_name": ob.created_by_name,
        "verified_by_name": ob.verified_by_name,
        "created_at": ob.created_at.isoformat() if ob.created_at else None,
        "updated_at": ob.updated_at.isoformat() if ob.updated_at else None,
        "fulfilled_at": ob.fulfilled_at.isoformat() if ob.fulfilled_at else None,
    }


@router.get("/benefit-sharing")
def list_benefit_sharing_obligations(
    community_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    stmt = select(BenefitSharingObligation).order_by(BenefitSharingObligation.created_at.desc())
    if community_id:
        stmt = stmt.where(BenefitSharingObligation.community_id == community_id)
    rows = list(db.scalars(stmt).all())
    policy_rules = {}
    if community_id:
        pol = get_active_policy(db, community_id)
        if pol:
            policy_rules = pol.policy_json.get("benefit_sharing_rules", {})
    return {
        "obligations": [_serialize_benefit_obligation(ob) for ob in rows],
        "active_policy_rules": policy_rules,
    }


@router.post("/benefit-sharing")
def create_benefit_sharing_obligation(
    payload: BenefitSharingObligationCreate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.get(Community, payload.community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    if payload.obligation_tier not in VALID_OBLIGATION_TIERS:
        raise HTTPException(
            status_code=400,
            detail=f"obligation_tier must be one of {sorted(VALID_OBLIGATION_TIERS)}.",
        )
    is_steward = is_community_steward_or_leader(actor, comm.id)
    if not is_steward:
        req = db.get(ResearchRequest, payload.request_id) if payload.request_id else None
        if req is None or (
            actor.user_id != req.requester_user_id and actor.user_id not in (req.approved_team_user_ids or [])
        ):
            raise HTTPException(
                status_code=403,
                detail="Only a Data Steward/Tribal Decision Maker or the request's researcher may record a benefit-sharing obligation.",
            )

    ob = BenefitSharingObligation(
        community_id=comm.id,
        request_id=payload.request_id,
        agreement_id=payload.agreement_id,
        product_request_id=payload.product_request_id,
        dataset_id=payload.dataset_id,
        obligation_tier=payload.obligation_tier,
        commercial_use_declared=payload.commercial_use_declared,
        dsi_derived=payload.dsi_derived,
        description=payload.description,
        monetary_terms_summary=payload.monetary_terms_summary,
        fulfillment_status="pledged",
        created_by_user_id=actor.user_id,
        created_by_name=actor.display_name,
    )
    db.add(ob)
    db.flush()

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="BENEFIT_SHARING_OBLIGATION_RECORDED",
        target_objects={
            "obligation_id": ob.id,
            "request_id": ob.request_id,
            "obligation_tier": ob.obligation_tier,
            "commercial_use_declared": ob.commercial_use_declared,
            "dsi_derived": ob.dsi_derived,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=ob.description,
    )
    db.commit()
    return {"obligation": _serialize_benefit_obligation(ob), "ledger_entry_hash": entry.entry_hash}


@router.post("/benefit-sharing/{obligation_id}/status")
def update_benefit_sharing_status(
    obligation_id: str,
    payload: BenefitSharingStatusUpdatePayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    ob = db.get(BenefitSharingObligation, obligation_id)
    if ob is None:
        raise HTTPException(status_code=404, detail="Benefit-sharing obligation not found.")
    if payload.fulfillment_status not in VALID_FULFILLMENT_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"fulfillment_status must be one of {sorted(VALID_FULFILLMENT_STATUSES)}.",
        )
    steward_only_statuses = {"fulfilled", "waived", "breached"}
    if payload.fulfillment_status in steward_only_statuses:
        _require_steward(actor, ob.community_id)
    elif not is_community_steward_or_leader(actor, ob.community_id):
        if ob.created_by_user_id != actor.user_id:
            raise HTTPException(
                status_code=403,
                detail="Only a governing steward or the obligation owner may update status.",
            )

    prev_status = ob.fulfillment_status
    ob.fulfillment_status = payload.fulfillment_status
    ob.fulfillment_evidence = payload.fulfillment_evidence
    if payload.fulfillment_status in steward_only_statuses:
        ob.verified_by_name = actor.display_name
    if payload.fulfillment_status == "fulfilled":
        ob.fulfilled_at = datetime.now(timezone.utc)

    pol = get_active_policy(db, ob.community_id)
    entry = append_ledger_entry(
        db,
        community_id=ob.community_id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="BENEFIT_SHARING_STATUS_UPDATED",
        target_objects={
            "obligation_id": ob.id,
            "previous_status": prev_status,
            "new_status": ob.fulfillment_status,
            "obligation_tier": ob.obligation_tier,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.fulfillment_evidence,
    )
    db.commit()
    return {"obligation": _serialize_benefit_obligation(ob), "ledger_entry_hash": entry.entry_hash}
