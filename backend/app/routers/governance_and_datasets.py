import json
from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_optional_actor, require_actor
from app.database import get_db
from app.models import (
    Agreement,
    BackupRecord,
    Community,
    CommunityPolicy,
    Dataset,
    Detection,
    PublishedRelease,
    ResearchProductRequest,
    ResearchRequest,
    Sample,
    SecuredWorkspace,
    TakedownManifest,
)
from app.schemas import (
    ActorContext,
    AgreementCreatePayload,
    CommunityModeUpdate,
    DatasetGovernanceUpdate,
    PolicyUpdatePayload,
    SampleOverrideUpdate,
)
from app.services.faire_ingest import (
    build_fairesheets_xlsx,
    parse_fairesheets_xlsx,
    validate_faire_payload,
)
from app.services.harmonization import harmonize_dataset_into_zone
from app.services.ledger import append_ledger_entry, verify_db_ledger
from app.services.policy_engine import (
    apply_spatial_precision,
    evaluate_dataset_read,
    get_active_policy,
    is_community_member,
    is_community_steward_or_leader,
    validate_policy_document,
)
from app.services.storage import ObjectStore, sync_encrypted_community_backup

router = APIRouter()


def _require_steward(actor: ActorContext, community_id: str):
    if not is_community_steward_or_leader(actor, community_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only a Data Steward or Tribal Decision Maker of the governing community may perform this action.",
        )


@router.get("/api/community/overview")
def get_community_overview(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.scalar(select(Community).where(Community.id == actor.community_id)) or db.scalar(
        select(Community).limit(1)
    )
    if comm is None:
        raise HTTPException(status_code=404, detail="No community configured.")
    if not is_community_member(actor, comm.id) and not (
        {"program_coordinator", "dauc_member", "tcec_member", "dag_advisor", "tag_advisor"} & set(actor.roles)
    ):
        raise HTTPException(status_code=403, detail="Denied: community governance overview requires steward or committee role.")

    policy = get_active_policy(db, comm.id)
    datasets = list(db.scalars(select(Dataset).where(Dataset.community_id == comm.id).order_by(Dataset.created_at.asc())).all())
    agreements = list(
        db.scalars(select(Agreement).where(Agreement.community_id == comm.id).order_by(Agreement.created_at.desc())).all()
    )
    workspaces = list(
        db.scalars(select(SecuredWorkspace).where(SecuredWorkspace.community_id == comm.id)).all()
    )
    requests = list(
        db.scalars(select(ResearchRequest).where(ResearchRequest.community_id == comm.id).order_by(ResearchRequest.created_at.desc())).all()
    )
    releases = list(
        db.scalars(select(PublishedRelease).where(PublishedRelease.community_id == comm.id).order_by(PublishedRelease.published_at.desc())).all()
    )
    takedowns = list(
        db.scalars(select(TakedownManifest).where(TakedownManifest.community_id == comm.id).order_by(TakedownManifest.created_at.desc())).all()
    )
    backups = list(
        db.scalars(select(BackupRecord).where(BackupRecord.community_id == comm.id).order_by(BackupRecord.created_at.desc()).limit(5)).all()
    )
    product_reqs = list(
        db.scalars(select(ResearchProductRequest).where(ResearchProductRequest.community_id == comm.id).order_by(ResearchProductRequest.created_at.desc())).all()
    )

    ds_summaries = []
    total_samples = 0
    total_sensitive = 0
    for ds in datasets:
        scount = db.scalar(select(func.count(Sample.id)).where(Sample.dataset_id == ds.id)) or 0
        sens_count = (
            db.scalar(
                select(func.count(Sample.id)).where(Sample.dataset_id == ds.id, Sample.culturally_sensitive.is_(True))
            )
            or 0
        )
        dcount = db.scalar(select(func.count(Detection.id)).where(Detection.dataset_id == ds.id)) or 0
        total_samples += scount
        total_sensitive += sens_count
        ds_summaries.append(
            {
                "id": ds.id,
                "project_id": ds.project_id,
                "title": ds.title,
                "plain_summary": ds.plain_summary,
                "ecosystem_type": ds.ecosystem_type,
                "default_consent_tier": ds.default_consent_tier,
                "external_precision_override": ds.external_precision_override,
                "sovereignty_label": ds.sovereignty_label,
                "tk_bc_labels": ds.tk_bc_labels,
                "indigenous_metadata_bundle": ds.indigenous_metadata_bundle,
                "zone_state": ds.zone_state,
                "status": ds.status,
                "last_governance_note": ds.last_governance_note,
                "sample_count": scount,
                "culturally_sensitive_sample_count": sens_count,
                "detection_count": dcount,
                "faire_validation_report": ds.faire_validation_report,
            }
        )

    ledger_check = verify_db_ledger(db)

    return {
        "community": {
            "id": comm.id,
            "slug": comm.slug,
            "name": comm.name,
            "is_fictional_seed": comm.is_fictional_seed,
            "territory_description": comm.territory_description,
            "watershed_name": comm.watershed_name,
            "participation_mode": comm.participation_mode,
            "harmonization_opt_in": comm.harmonization_opt_in,
            "federated_listing_enabled": comm.federated_listing_enabled,
            "local_contexts_project_id": comm.local_contexts_project_id,
            "local_contexts_hub_url": comm.local_contexts_hub_url,
            "indigenous_authority_statement": comm.indigenous_authority_statement,
            "custodian_contact": comm.custodian_contact,
        },
        "active_policy": {
            "id": policy.id,
            "version": policy.version,
            "rationale": policy.rationale,
            "policy_json": policy.policy_json,
        }
        if policy
        else None,
        "metrics": {
            "dataset_count": len(datasets),
            "total_samples": total_samples,
            "culturally_sensitive_samples": total_sensitive,
            "active_workspaces": sum(1 for w in workspaces if w.status == "active"),
            "pending_requests": sum(
                1
                for r in requests
                if r.status in {"gate1_pending", "gate2_dauc_review", "gate2_tribal_review"}
            ),
            "pending_gate3_products": sum(
                1 for p in product_reqs if p.status in {"pending_dauc", "pending_tribal_decision"}
            ),
            "published_releases": sum(1 for rel in releases if rel.status == "published"),
            "revoked_releases": sum(1 for rel in releases if rel.status == "revoked"),
        },
        "datasets": ds_summaries,
        "agreements": [
            {
                "id": a.id,
                "agreement_type": a.agreement_type,
                "title": a.title,
                "status": a.status,
                "counterparty_name": a.counterparty_name,
                "research_group_name": a.research_group_name,
                "approved_user_ids": a.approved_user_ids,
                "dataset_ids": a.dataset_ids,
                "storage_key": a.storage_key,
                "signed_by_community": a.signed_by_community,
                "signed_by_counterparty": a.signed_by_counterparty,
                "terms_json": a.terms_json,
                "created_at": a.created_at.isoformat(),
            }
            for a in agreements
        ],
        "workspaces": [
            {
                "id": w.id,
                "request_id": w.request_id,
                "workspace_name": w.workspace_name,
                "research_group_name": w.research_group_name,
                "approved_user_ids": w.approved_user_ids,
                "dataset_ids": w.dataset_ids,
                "download_disabled": w.download_disabled,
                "status": w.status,
            }
            for w in workspaces
        ],
        "releases": [
            {
                "id": rel.id,
                "dataset_id": rel.dataset_id,
                "target_portal": rel.target_portal,
                "applied_tier": rel.applied_tier,
                "applied_precision": rel.applied_precision,
                "exported_record_count": rel.exported_record_count,
                "excluded_sensitive_count": rel.excluded_sensitive_count,
                "payload_sha256": rel.payload_sha256,
                "status": rel.status,
                "ledger_entry_hash": rel.ledger_entry_hash,
                "published_at": rel.published_at.isoformat(),
                "revoked_at": rel.revoked_at.isoformat() if rel.revoked_at else None,
            }
            for rel in releases
        ],
        "takedowns": [
            {
                "id": t.id,
                "release_id": t.release_id,
                "dataset_id": t.dataset_id,
                "reason": t.reason,
                "manifest_sha256": t.manifest_sha256,
                "manifest_json": t.manifest_json,
                "created_at": t.created_at.isoformat(),
            }
            for t in takedowns
        ],
        "backups": [
            {
                "id": b.id,
                "remote_sftp_path": b.remote_sftp_path,
                "bundle_sha256": b.bundle_sha256,
                "encrypted_bytes": b.encrypted_bytes,
                "transport_method": b.transport_method,
                "included_counts": b.included_counts,
                "created_at": b.created_at.isoformat(),
            }
            for b in backups
        ],
        "ledger_verification": ledger_check,
    }


@router.patch("/api/community/{community_id}/mode")
def update_community_participation_mode(
    community_id: str,
    payload: CommunityModeUpdate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    _require_steward(actor, community_id)
    comm = db.get(Community, community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    if payload.participation_mode not in {"storage_only", "research_with_conditions", "available_broadly"}:
        raise HTTPException(status_code=400, detail="Invalid D4I participation mode.")

    prev = comm.participation_mode
    comm.participation_mode = payload.participation_mode
    comm.harmonization_opt_in = False if payload.participation_mode == "storage_only" else payload.harmonization_opt_in
    comm.federated_listing_enabled = (
        False if payload.participation_mode == "storage_only" else payload.federated_listing_enabled
    )

    policy = get_active_policy(db, comm.id)
    pol_ver = f"v{policy.version}" if policy else "v0"
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="COMMUNITY_MODE_UPDATED",
        target_objects={
            "previous_mode": prev,
            "new_mode": comm.participation_mode,
            "harmonization_opt_in": comm.harmonization_opt_in,
            "federated_listing_enabled": comm.federated_listing_enabled,
        },
        policy_version_id=pol_ver,
        rationale=payload.reason,
    )
    db.commit()
    return {
        "community_id": comm.id,
        "participation_mode": comm.participation_mode,
        "harmonization_opt_in": comm.harmonization_opt_in,
        "federated_listing_enabled": comm.federated_listing_enabled,
        "ledger_entry_hash": entry.entry_hash,
    }


@router.get("/api/community/{community_id}/policy")
def get_community_policy(
    community_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.get(Community, community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    pol = get_active_policy(db, community_id)
    if pol is None:
        raise HTTPException(status_code=404, detail="No active policy.")
    return {
        "id": pol.id,
        "community_id": pol.community_id,
        "version": pol.version,
        "rationale": pol.rationale,
        "policy_json": pol.policy_json,
        "created_by": pol.created_by,
        "created_at": pol.created_at.isoformat(),
    }


@router.put("/api/community/{community_id}/policy")
def update_community_policy(
    community_id: str,
    payload: PolicyUpdatePayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    _require_steward(actor, community_id)
    errors = validate_policy_document(payload.policy_json)
    if errors:
        raise HTTPException(status_code=400, detail={"validation_errors": errors})

    current = get_active_policy(db, community_id)
    next_version = 1 if current is None else (current.version + 1)
    if current is not None:
        current.is_active = False

    new_pol = CommunityPolicy(
        community_id=community_id,
        version=next_version,
        is_active=True,
        policy_json=payload.policy_json,
        rationale=payload.rationale,
        created_by=actor.username,
    )
    db.add(new_pol)
    db.flush()

    entry = append_ledger_entry(
        db,
        community_id=community_id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="POLICY_VERSION_PUBLISHED",
        target_objects={"policy_id": new_pol.id, "new_version": next_version},
        policy_version_id=f"v{next_version}",
        rationale=payload.rationale,
    )
    db.commit()
    return {
        "policy_id": new_pol.id,
        "version": new_pol.version,
        "ledger_entry_hash": entry.entry_hash,
    }


@router.post("/api/community/{community_id}/agreements")
def create_agreement(
    community_id: str,
    payload: AgreementCreatePayload,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    _require_steward(actor, community_id)
    comm = db.get(Community, community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    allowed_types = {
        "data_upload_and_storage",
        "interconnectivity_security",
        "data_transfer_ownership_and_use",
    }
    if payload.agreement_type not in allowed_types:
        raise HTTPException(status_code=400, detail=f"agreement_type must be one of {sorted(allowed_types)}")

    store = ObjectStore()
    doc_bytes = json.dumps(payload.model_dump(), indent=2).encode("utf-8")
    key = ObjectStore.build_community_key(
        comm.slug, "agreements", f"agr_{payload.agreement_type}_{len(doc_bytes)}.json"
    )
    uri = store.put_bytes(key, doc_bytes, "application/json")

    agr = Agreement(
        community_id=comm.id,
        agreement_type=payload.agreement_type,
        title=payload.title,
        status="executed",
        counterparty_name=payload.counterparty_name,
        research_group_name=payload.research_group_name,
        approved_user_ids=payload.approved_user_ids,
        dataset_ids=payload.dataset_ids,
        terms_json=payload.terms_json,
        storage_key=uri,
        signed_by_community=payload.signed_by_community or actor.display_name,
        signed_by_counterparty=payload.signed_by_counterparty,
    )
    db.add(agr)
    db.flush()

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="AGREEMENT_EXECUTED",
        target_objects={
            "agreement_id": agr.id,
            "agreement_type": agr.agreement_type,
            "approved_user_ids": agr.approved_user_ids,
            "storage_key": uri,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=f"Executed D4I {agr.agreement_type} agreement.",
    )
    db.commit()
    return {"agreement_id": agr.id, "storage_key": uri, "ledger_entry_hash": entry.entry_hash}


@router.post("/api/community/{community_id}/backup")
def trigger_partner_sftp_backup(
    community_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    _require_steward(actor, community_id)
    comm = db.get(Community, community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")
    rec = sync_encrypted_community_backup(db, comm)
    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="ENCRYPTED_PARTNER_BACKUP_SYNCED",
        target_objects={
            "backup_id": rec.id,
            "bundle_sha256": rec.bundle_sha256,
            "remote_sftp_path": rec.remote_sftp_path,
            "transport_method": rec.transport_method,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale="Manual encrypted backup sync to partner SFTP server over SSH key.",
    )
    db.commit()
    return {
        "backup_id": rec.id,
        "bundle_sha256": rec.bundle_sha256,
        "remote_sftp_path": rec.remote_sftp_path,
        "encrypted_bytes": rec.encrypted_bytes,
        "transport_method": rec.transport_method,
        "ledger_entry_hash": entry.entry_hash,
    }


@router.get("/api/datasets/{dataset_id}")
def get_dataset_detail(
    dataset_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext | None = Depends(get_optional_actor),
):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    comm = db.get(Community, ds.community_id)
    assert comm is not None
    pol = get_active_policy(db, comm.id)

    decision = evaluate_dataset_read(
        actor=actor,
        community=comm,
        dataset=ds,
        policy=pol,
    )
    if not decision.allowed:
        append_ledger_entry(
            db,
            community_id=comm.id,
            actor_id=actor.user_id if actor else "anonymous",
            actor_name=actor.display_name if actor else "Anonymous Caller",
            actor_role=",".join(actor.roles) if actor else "unauthenticated",
            action_type="DATASET_READ_DENIED",
            target_objects={"dataset_id": ds.id, "project_id": ds.project_id},
            policy_version_id=decision.policy_version_id,
            rationale=decision.reason,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=decision.reason)

    samples = list(db.scalars(select(Sample).where(Sample.dataset_id == ds.id).order_by(Sample.samp_name.asc())).all())
    detections = list(db.scalars(select(Detection).where(Detection.dataset_id == ds.id)).all())
    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id if actor else "anonymous",
        actor_name=actor.display_name if actor else "Anonymous",
        actor_role=",".join(actor.roles) if actor else "none",
        action_type="DATASET_READ_AUTHORIZED",
        target_objects={"dataset_id": ds.id, "view_form": decision.view_form},
        policy_version_id=decision.policy_version_id,
        rationale=decision.reason,
    )
    db.commit()

    return {
        "dataset": {
            "id": ds.id,
            "project_id": ds.project_id,
            "title": ds.title,
            "plain_summary": ds.plain_summary,
            "ecosystem_type": ds.ecosystem_type,
            "default_consent_tier": ds.default_consent_tier,
            "external_precision_override": ds.external_precision_override,
            "sovereignty_label": ds.sovereignty_label,
            "tk_bc_labels": ds.tk_bc_labels,
            "indigenous_metadata_bundle": ds.indigenous_metadata_bundle,
            "faire_project_metadata": ds.faire_project_metadata,
            "faire_validation_report": ds.faire_validation_report,
            "zone_state": ds.zone_state,
            "status": ds.status,
            "last_governance_note": ds.last_governance_note,
        },
        "samples": [
            {
                "id": s.id,
                "samp_name": s.samp_name,
                "event_date": s.event_date,
                "decimal_latitude": s.decimal_latitude,
                "decimal_longitude": s.decimal_longitude,
                "geo_loc_name": s.geo_loc_name,
                "habitat": s.habitat,
                "samp_collect_device": s.samp_collect_device,
                "target_gene": s.target_gene,
                "consent_tier_override": s.consent_tier_override,
                "location_precision_override": s.location_precision_override,
                "culturally_sensitive": s.culturally_sensitive,
                "cultural_sensitivity_note": s.cultural_sensitivity_note,
            }
            for s in samples
        ],
        "detection_count": len(detections),
        "detections_preview": [
            {
                "id": d.id,
                "sample_id": d.sample_id,
                "asv_id": d.asv_id,
                "scientific_name": d.scientific_name,
                "vernacular_name": d.vernacular_name,
                "read_count": d.read_count,
                "confidence": d.confidence,
                "target_gene": d.target_gene,
                "culturally_significant_species": d.culturally_significant_species,
            }
            for d in detections[:50]
        ],
    }


@router.get("/api/datasets/{dataset_id}/raw-download")
def attempt_raw_file_download(
    dataset_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext | None = Depends(get_optional_actor),
):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    comm = db.get(Community, ds.community_id)
    assert comm is not None
    pol = get_active_policy(db, comm.id)

    decision = evaluate_dataset_read(
        actor=actor,
        community=comm,
        dataset=ds,
        policy=pol,
        attempt_raw_download=True,
    )
    if not decision.allowed or not decision.raw_download_allowed:
        append_ledger_entry(
            db,
            community_id=comm.id,
            actor_id=actor.user_id if actor else "anonymous",
            actor_name=actor.display_name if actor else "Anonymous Caller",
            actor_role=",".join(actor.roles) if actor else "unauthenticated",
            action_type="RAW_DOWNLOAD_DENIED",
            target_objects={"dataset_id": ds.id, "project_id": ds.project_id},
            policy_version_id=decision.policy_version_id,
            rationale=decision.reason,
        )
        db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=decision.reason)

    store = ObjectStore()
    raw_bytes = store.get_bytes(ds.raw_storage_key)
    append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="STEWARD_RAW_WORKBOOK_EXPORTED",
        target_objects={"dataset_id": ds.id, "raw_storage_key": ds.raw_storage_key},
        policy_version_id=decision.policy_version_id,
        rationale="Governing Community Data Steward downloaded raw FAIRe workbook.",
    )
    db.commit()
    return Response(
        content=raw_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{ds.project_id}_FAIReSheets.xlsx"'},
    )


@router.get("/api/datasets/{dataset_id}/map-comparison")
def get_side_by_side_map_comparison(
    dataset_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    """
    Dashboard Side-by-Side Map endpoint:
    Shows samples at the exact precision the community sees internally alongside
    what the public / external biodiversity view sees under the active policy & tier.
    """
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    comm = db.get(Community, ds.community_id)
    assert comm is not None
    if not is_community_member(actor, comm.id):
        raise HTTPException(
            status_code=403,
            detail="Side-by-side exact vs. public comparison map is restricted to governing community members.",
        )

    pol = get_active_policy(db, comm.id)
    assert pol is not None
    samples = list(db.scalars(select(Sample).where(Sample.dataset_id == ds.id).order_by(Sample.samp_name.asc())).all())

    points = []
    for s in samples:
        internal_view = apply_spatial_precision(
            sample=s, community=comm, dataset=ds, policy_json=pol.policy_json, context="community_internal"
        )
        workspace_view = apply_spatial_precision(
            sample=s, community=comm, dataset=ds, policy_json=pol.policy_json, context="workspace"
        )
        public_view = apply_spatial_precision(
            sample=s, community=comm, dataset=ds, policy_json=pol.policy_json, context="external"
        )
        # If community mode is storage_only or dataset status != active, public view is completely withheld
        if comm.participation_mode == "storage_only" or ds.status != "active":
            public_view = {
                "applied_precision": "withheld",
                "decimalLatitude": None,
                "decimalLongitude": None,
                "coordinateUncertaintyInMeters": None,
                "dataGeneralizations": "Dataset not externally visible.",
                "informationWithheld": "Withheld by community mode or restriction.",
                "effective_tier": s.consent_tier_override or ds.default_consent_tier,
            }
        points.append(
            {
                "sample_id": s.id,
                "samp_name": s.samp_name,
                "habitat": s.habitat,
                "geo_loc_name": s.geo_loc_name,
                "culturally_sensitive": s.culturally_sensitive,
                "cultural_sensitivity_note": s.cultural_sensitivity_note,
                "consent_tier_override": s.consent_tier_override,
                "community_view": internal_view,
                "workspace_view": workspace_view,
                "public_view": public_view,
            }
        )

    return {
        "dataset_id": ds.id,
        "title": ds.title,
        "default_consent_tier": ds.default_consent_tier,
        "community_participation_mode": comm.participation_mode,
        "points": points,
    }


@router.patch("/api/datasets/{dataset_id}/governance")
def update_dataset_governance(
    dataset_id: str,
    payload: DatasetGovernanceUpdate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    _require_steward(actor, ds.community_id)

    pol = get_active_policy(db, ds.community_id)
    assert pol is not None
    if payload.consent_tier not in pol.policy_json.get("tiers", {}):
        raise HTTPException(status_code=400, detail=f"Unknown consent tier '{payload.consent_tier}'.")

    prev_tier = ds.default_consent_tier
    ds.default_consent_tier = payload.consent_tier
    ds.external_precision_override = payload.external_precision_override
    if payload.sovereignty_label is not None:
        ds.sovereignty_label = payload.sovereignty_label
    if payload.tk_bc_labels is not None:
        ds.tk_bc_labels = payload.tk_bc_labels
    ds.status = "active" if payload.consent_tier != "closed" else "active"
    ds.last_governance_note = payload.reason

    entry = append_ledger_entry(
        db,
        community_id=ds.community_id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="DATASET_GOVERNANCE_UPDATED",
        target_objects={
            "dataset_id": ds.id,
            "project_id": ds.project_id,
            "previous_tier": prev_tier,
            "new_tier": ds.default_consent_tier,
            "external_precision_override": ds.external_precision_override,
            "tk_bc_labels": [l.get("code") for l in (ds.tk_bc_labels or [])],
        },
        policy_version_id=f"v{pol.version}",
        rationale=payload.reason,
    )
    db.commit()
    return {
        "dataset_id": ds.id,
        "default_consent_tier": ds.default_consent_tier,
        "external_precision_override": ds.external_precision_override,
        "status": ds.status,
        "ledger_entry_hash": entry.entry_hash,
    }


@router.patch("/api/samples/{sample_id}/override")
def update_sample_override(
    sample_id: str,
    payload: SampleOverrideUpdate,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    samp = db.get(Sample, sample_id)
    if samp is None:
        raise HTTPException(status_code=404, detail="Sample not found.")
    ds = db.get(Dataset, samp.dataset_id)
    assert ds is not None
    _require_steward(actor, ds.community_id)

    samp.consent_tier_override = payload.consent_tier_override
    samp.location_precision_override = payload.location_precision_override
    if payload.culturally_sensitive is not None:
        samp.culturally_sensitive = payload.culturally_sensitive
    if payload.cultural_sensitivity_note is not None:
        samp.cultural_sensitivity_note = payload.cultural_sensitivity_note

    pol = get_active_policy(db, ds.community_id)
    entry = append_ledger_entry(
        db,
        community_id=ds.community_id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="SAMPLE_SOVEREIGNTY_OVERRIDE_UPDATED",
        target_objects={
            "sample_id": samp.id,
            "samp_name": samp.samp_name,
            "dataset_id": ds.id,
            "consent_tier_override": samp.consent_tier_override,
            "location_precision_override": samp.location_precision_override,
            "culturally_sensitive": samp.culturally_sensitive,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=payload.reason,
    )
    db.commit()
    return {"sample_id": samp.id, "ledger_entry_hash": entry.entry_hash}


@router.get("/api/datasets/template/fairesheets.xlsx")
def download_faire_template(db: Session = Depends(get_db)):
    base_pid = "TCSC-NEW-2026-16S"
    candidate_pid = base_pid
    suffix = 2
    while db.scalar(select(Dataset).where(Dataset.project_id == candidate_pid)) is not None:
        candidate_pid = f"{base_pid}-{suffix}"
        suffix += 1

    xlsx_bytes = build_fairesheets_xlsx(
        project_metadata={
            "project_id": candidate_pid,
            "project_name": "Community Headwater Tributary eDNA Check",
            "project_contact": "Nadia Tahoma <steward@tidelands-demo.example.org>",
            "checkls_ver": "FAIRe-NOAA-v1.0.2",
            "assay_name": "16S-Vert-V5",
            "assay_type": "metabarcoding",
            "target_gene": "16S rRNA",
            "pcr_primer_forward": "TAGAACAGGCTCCTCTAG",
            "pcr_primer_reverse": "TTAGATACCCCACTATGC",
            "sop": "https://protocols.io/view/faire-tributary-sop",
            "otu_db": "NCBI RefSeq + Local Voucher Library",
            "otu_class_appr": "DADA2 exact ASV",
            "seq_meth": "Illumina MiSeq",
        },
        samples=[
            {
                "samp_name": "TRIB-01",
                "eventDate": "2026-10-04",
                "decimalLatitude": 47.1421,
                "decimalLongitude": -122.6512,
                "geo_loc_name": "USA: Cedar-Fall Headwater Fork",
                "habitat": "cold spring pool",
                "env_broad_scale": "freshwater river biome [ENVO:01000253]",
                "env_local_scale": "spring pool [ENVO:00000027]",
                "env_medium": "river water [ENVO:00002011]",
                "samp_collect_device": "Sterivex 0.22um capsule",
                "samp_vol_we_dna_ext": 1000.0,
                "informationWithheld": "",
                "dataGeneralization": "",
            },
            {
                "samp_name": "TRIB-02",
                "eventDate": "2026-10-04",
                "decimalLatitude": 47.1498,
                "decimalLongitude": -122.6589,
                "geo_loc_name": "USA: Cedar-Fall Elder Cedar Seeps",
                "habitat": "riparian seep",
                "env_broad_scale": "freshwater river biome [ENVO:01000253]",
                "env_local_scale": "headwater seep [ENVO:00000027]",
                "env_medium": "river water [ENVO:00002011]",
                "samp_collect_device": "Sterivex 0.22um capsule",
                "samp_vol_we_dna_ext": 1000.0,
                "informationWithheld": "Sacred cedar medicinal seep coordinates withheld.",
                "dataGeneralization": "Withheld externally.",
            },
        ],
        detections=[
            {
                "samp_name": "TRIB-01",
                "asv_id": "ASV_16S_01",
                "scientific_name": "Oncorhynchus kisutch",
                "vernacular_name": "Coho salmon",
                "read_count": 2140,
                "confidence": 0.99,
                "dna_sequence": "TAGAACAGGCTCCTCTAGAGGGATATGAAGCACCGCCAGGTCCT",
            },
            {
                "samp_name": "TRIB-02",
                "asv_id": "ASV_16S_02",
                "scientific_name": "Ascaphus truei",
                "vernacular_name": "Coastal tailed frog",
                "read_count": 980,
                "confidence": 0.98,
                "dna_sequence": "TAGAACAGGCTCCTCTAGAGGGACTAGAAGCACCGCCAGGTCCT",
            },
        ],
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="FAIReSheets_Community_Template.xlsx"'},
    )


@router.post("/api/datasets/ingest-faire")
async def ingest_faire_workbook(
    workbook: UploadFile = File(...),
    community_id: str = Form(...),
    consent_tier: str = Form("closed"),
    sovereignty_label: str = Form("Tribal Sovereign Data — CARE & OCAP Governed"),
    ecosystem_type: str = Form("freshwater_stream"),
    tk_bc_label_codes: str = Form("BC_P,BC_CV,TK_A"),
    override_project_id: str = Form(""),
    validate_only: bool = Form(False),
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    _require_steward(actor, community_id)
    comm = db.get(Community, community_id)
    if comm is None:
        raise HTTPException(status_code=404, detail="Community not found.")

    raw_bytes = await workbook.read()
    try:
        project_meta, samples_list, detections_list = parse_fairesheets_xlsx(raw_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Could not read .xlsx workbook '{workbook.filename}': {exc}",
        ) from exc

    if override_project_id and override_project_id.strip():
        project_meta["project_id"] = override_project_id.strip()

    from app.seed import LOCAL_CONTEXTS_CATALOG

    wanted_codes = {c.strip() for c in tk_bc_label_codes.split(",") if c.strip()}
    chosen_labels = [l for l in LOCAL_CONTEXTS_CATALOG if l["code"] in wanted_codes]
    imb = {
        "governing_authority": comm.name,
        "fpic_status": "Registered by Community Data Steward",
        "fpic_agreement_id": "agr-upload-001",
        "custodian_contact": comm.custodian_contact,
    }

    report = validate_faire_payload(
        project_metadata=project_meta,
        samples=samples_list,
        detections=detections_list,
        indigenous_bundle=imb,
        tk_bc_labels=chosen_labels,
    )

    if validate_only or not report["valid"]:
        return {
            "ingested": False,
            "validation_report": report,
        }

    project_id = str(project_meta["project_id"]).strip()
    if db.scalar(select(Dataset).where(Dataset.project_id == project_id)) is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Dataset with project_id '{project_id}' is already registered. "
                "Enter a new ID in 'Override Project ID' (or edit project_id in the projectMetadata tab) to register a new copy."
            ),
        )

    store = ObjectStore()
    raw_key = ObjectStore.build_community_key(comm.slug, "raw", f"{project_id}_FAIReSheets.xlsx")
    raw_uri = store.put_bytes(
        raw_key,
        raw_bytes,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )

    ds = Dataset(
        project_id=project_id,
        community_id=comm.id,
        title=str(project_meta.get("project_name", project_id)),
        plain_summary=f"Ingested FAIRe workbook ({len(samples_list)} samples, {len(detections_list)} detections).",
        ecosystem_type=ecosystem_type,
        collection_summary=f"Collected via {samples_list[0].get('samp_collect_device', 'field sampler')}; target marker {project_meta.get('target_gene', '')}.",
        default_consent_tier=consent_tier,
        sovereignty_label=sovereignty_label,
        tk_bc_labels=chosen_labels,
        indigenous_metadata_bundle=imb,
        faire_project_metadata=project_meta,
        faire_field_names=report["present_faire_terms"],
        faire_validation_report=report,
        zone_state="raw_only",
        raw_storage_key=raw_uri,
        last_governance_note="Ingested via FAIReSheets upload.",
    )
    db.add(ds)
    db.flush()

    samp_lookup: dict[str, Sample] = {}
    for s in samples_list:
        info_w = str(s.get("informationWithheld") or "")
        is_sens = bool(info_w.strip())
        try:
            vol_ml = float(s.get("samp_vol_we_dna_ext") or 1000.0)
        except (TypeError, ValueError):
            vol_ml = 1000.0
        samp_obj = Sample(
            dataset_id=ds.id,
            samp_name=str(s["samp_name"]).strip(),
            event_date=str(s["eventDate"]),
            decimal_latitude=float(str(s["decimalLatitude"]).strip()),
            decimal_longitude=float(str(s["decimalLongitude"]).strip()),
            geo_loc_name=str(s["geo_loc_name"]),
            habitat=str(s.get("habitat", "aquatic")),
            env_broad_scale=str(s["env_broad_scale"]),
            env_local_scale=str(s["env_local_scale"]),
            env_medium=str(s["env_medium"]),
            samp_collect_device=str(s["samp_collect_device"]),
            water_volume_filtered_ml=vol_ml,
            target_gene=str(project_meta.get("target_gene", "")),
            sequencing_lab=str(project_meta.get("seq_meth", "Community Lab")),
            information_withheld=info_w,
            data_generalization=str(s.get("dataGeneralization") or ""),
            culturally_sensitive=is_sens,
            location_precision_override="withheld" if is_sens else None,
        )
        db.add(samp_obj)
        samp_lookup[samp_obj.samp_name] = samp_obj
    db.flush()

    for d in detections_list:
        parent = samp_lookup[str(d["samp_name"]).strip()]
        db.add(
            Detection(
                sample_id=parent.id,
                dataset_id=ds.id,
                asv_id=str(d["asv_id"]),
                scientific_name=str(d["scientific_name"]),
                vernacular_name=str(d.get("vernacular_name") or ""),
                read_count=int(float(str(d["read_count"]).strip())),
                confidence=float(str(d["confidence"]).strip()),
                assay_name=str(project_meta.get("assay_name", "")),
                target_gene=str(project_meta.get("target_gene", "")),
                dna_sequence=str(d["dna_sequence"]),
                pcr_primer_forward=str(project_meta.get("pcr_primer_forward", "")),
                pcr_primer_reverse=str(project_meta.get("pcr_primer_reverse", "")),
            )
        )

    pol = get_active_policy(db, comm.id)
    entry = append_ledger_entry(
        db,
        community_id=comm.id,
        actor_id=actor.user_id,
        actor_name=actor.display_name,
        actor_role=",".join(actor.roles),
        action_type="DATASET_INGESTED",
        target_objects={
            "dataset_id": ds.id,
            "project_id": ds.project_id,
            "samples": len(samples_list),
            "detections": len(detections_list),
            "consent_tier": consent_tier,
        },
        policy_version_id=f"v{pol.version}" if pol else "v0",
        rationale=f"Ingested validated FAIRe workbook '{workbook.filename}'.",
    )
    db.commit()
    return {
        "ingested": True,
        "dataset_id": ds.id,
        "project_id": ds.project_id,
        "validation_report": report,
        "ledger_entry_hash": entry.entry_hash,
    }


@router.post("/api/datasets/{dataset_id}/harmonize")
def trigger_harmonization(
    dataset_id: str,
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise HTTPException(status_code=404, detail="Dataset not found.")
    _require_steward(actor, ds.community_id)
    comm = db.get(Community, ds.community_id)
    assert comm is not None
    try:
        res = harmonize_dataset_into_zone(
            db,
            community=comm,
            dataset=ds,
            actor_id=actor.user_id,
            actor_name=actor.display_name,
            actor_role=",".join(actor.roles),
        )
        db.commit()
        return res
    except PermissionError as exc:
        db.commit()
        raise HTTPException(status_code=403, detail=str(exc)) from exc
