from datetime import datetime, timezone
import hashlib
import json
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Agreement,
    Community,
    CulturalCertification,
    Dataset,
    PublishedRelease,
    ResearchProductRequest,
    ResearchRequest,
    SecuredWorkspace,
    TakedownManifest,
)
from app.services.ledger import append_ledger_entry
from app.services.policy_engine import get_active_policy


def revoke_dataset_or_tier(
    db: Session,
    *,
    community: Community,
    dataset: Dataset,
    actor_id: str,
    actor_name: str,
    actor_role: str,
    reason: str,
    new_consent_tier: str = "closed",
) -> dict[str, Any]:
    """
    Revokes external access/exports on a dataset, transitions its tier (default 'closed'),
    suspends/revokes downstream workspaces relying solely on it or strips access, marks
    all active PublishedRelease records as 'revoked', and generates signed TakedownManifests.
    """
    policy = get_active_policy(db, community.id)
    pol_ver = f"v{policy.version}" if policy else "v0"
    previous_tier = dataset.default_consent_tier
    dataset.default_consent_tier = new_consent_tier
    if new_consent_tier == "closed":
        dataset.status = "restricted"
    dataset.last_governance_note = f"Revoked ({datetime.now(timezone.utc).date().isoformat()}): {reason}"

    # Propagate to active PublishedReleases for this dataset
    active_releases = list(
        db.scalars(
            select(PublishedRelease).where(
                PublishedRelease.dataset_id == dataset.id,
                PublishedRelease.status == "published",
            )
        ).all()
    )

    # Propagate to active workspaces preloaded with this dataset if tier is now closed
    affected_workspaces: list[str] = []
    if new_consent_tier == "closed":
        workspaces = list(
            db.scalars(
                select(SecuredWorkspace).where(
                    SecuredWorkspace.community_id == community.id,
                    SecuredWorkspace.status == "active",
                )
            ).all()
        )
        for ws in workspaces:
            if dataset.id in (ws.dataset_ids or []):
                remaining = [did for did in (ws.dataset_ids or []) if did != dataset.id]
                ws.dataset_ids = remaining
                if not remaining:
                    ws.status = "revoked"
                affected_workspaces.append(ws.id)

    ledger_entry = append_ledger_entry(
        db,
        community_id=community.id,
        actor_id=actor_id,
        actor_name=actor_name,
        actor_role=actor_role,
        action_type="DATASET_ACCESS_AND_RELEASES_REVOKED",
        target_objects={
            "dataset_id": dataset.id,
            "project_id": dataset.project_id,
            "previous_tier": previous_tier,
            "new_tier": new_consent_tier,
            "revoked_release_ids": [r.id for r in active_releases],
            "affected_workspace_ids": affected_workspaces,
        },
        policy_version_id=pol_ver,
        rationale=reason,
    )

    manifests_created: list[TakedownManifest] = []
    now = datetime.now(timezone.utc)
    for rel in active_releases:
        rel.status = "revoked"
        rel.revoked_at = now
        prod_req = db.get(ResearchProductRequest, rel.product_request_id)
        if prod_req:
            prod_req.status = "revoked"

        manifest_doc = {
            "manifest_type": "SOVEREIGN_EDNA_TAKEDOWN_NOTICE_V1",
            "issued_at_utc": now.isoformat(),
            "governing_community": {
                "id": community.id,
                "name": community.name,
                "custodian_contact": community.custodian_contact,
                "local_contexts_project_id": community.local_contexts_project_id,
            },
            "revoked_dataset": {
                "dataset_id": dataset.id,
                "project_id": dataset.project_id,
                "title": dataset.title,
                "sovereignty_label": dataset.sovereignty_label,
                "tk_bc_labels": [lbl.get("code") for lbl in (dataset.tk_bc_labels or [])],
            },
            "revoked_release": {
                "release_id": rel.id,
                "target_portal": rel.target_portal,
                "original_dwca_payload_sha256": rel.payload_sha256,
                "original_publish_ledger_hash": rel.ledger_entry_hash,
                "external_tracking_ids": rel.external_tracking_ids,
                "revoked_occurrence_count": rel.exported_record_count,
                "revoked_occurrence_ids": rel.exported_occurrence_ids,
            },
            "revocation_authority": {
                "revoked_by": actor_name,
                "role": actor_role,
                "reason": reason,
                "revocation_ledger_sequence_id": ledger_entry.sequence_id,
                "revocation_ledger_entry_hash": ledger_entry.entry_hash,
                "revocation_ledger_signature": ledger_entry.signature,
            },
            "requested_aggregator_action": (
                "Immediately purge or tomb-stone the listed Darwin Core occurrenceIDs and DNA-derived extension "
                "records from OBIS/GBIF indexes and acknowledge receipt to the governing Tribal Data Steward."
            ),
        }
        canonical_manifest = json.dumps(manifest_doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest_sha = hashlib.sha256(canonical_manifest).hexdigest()

        tm = TakedownManifest(
            release_id=rel.id,
            community_id=community.id,
            dataset_id=dataset.id,
            reason=reason,
            manifest_json=manifest_doc,
            manifest_sha256=manifest_sha,
            ledger_entry_hash=ledger_entry.entry_hash,
        )
        db.add(tm)
        manifests_created.append(tm)

    db.flush()
    return {
        "dataset_id": dataset.id,
        "new_consent_tier": dataset.default_consent_tier,
        "dataset_status": dataset.status,
        "revoked_releases_count": len(active_releases),
        "affected_workspaces_count": len(affected_workspaces),
        "takedown_manifests": [
            {
                "id": m.id,
                "release_id": m.release_id,
                "manifest_sha256": m.manifest_sha256,
                "manifest_json": m.manifest_json,
            }
            for m in manifests_created
        ],
        "ledger_entry_hash": ledger_entry.entry_hash,
    }


def revoke_research_request_and_workspace(
    db: Session,
    *,
    community: Community,
    research_request: ResearchRequest,
    actor_id: str,
    actor_name: str,
    actor_role: str,
    reason: str,
) -> dict[str, Any]:
    policy = get_active_policy(db, community.id)
    pol_ver = f"v{policy.version}" if policy else "v0"

    research_request.status = "revoked"
    research_request.current_gate = "REVOKED"
    research_request.revocation_reason = reason

    ws = db.scalar(select(SecuredWorkspace).where(SecuredWorkspace.request_id == research_request.id))
    if ws:
        ws.status = "revoked"

    if research_request.agreement_id:
        agr = db.get(Agreement, research_request.agreement_id)
        if agr:
            agr.status = "revoked"

    entry = append_ledger_entry(
        db,
        community_id=community.id,
        actor_id=actor_id,
        actor_name=actor_name,
        actor_role=actor_role,
        action_type="RESEARCH_REQUEST_REVOKED",
        target_objects={
            "request_id": research_request.id,
            "workspace_id": ws.id if ws else None,
            "agreement_id": research_request.agreement_id,
            "research_group": research_request.research_group_name,
        },
        policy_version_id=pol_ver,
        rationale=reason,
    )
    db.flush()
    return {
        "request_id": research_request.id,
        "status": research_request.status,
        "workspace_status": ws.status if ws else None,
        "ledger_entry_hash": entry.entry_hash,
    }


def decertify_actor_and_revoke_access(
    db: Session,
    *,
    community: Community,
    certification: CulturalCertification,
    actor_id: str,
    actor_name: str,
    actor_role: str,
    reason: str,
) -> dict[str, Any]:
    """
    Marks a CulturalCertification as 'decertified', immediately strips subject_id from
    approved_user_ids on all active SecuredWorkspace and executed Agreement rows
    (revoking any workspace/agreement whose approved_user_ids becomes empty), and appends
    ACTOR_DECERTIFIED_AND_ACCESS_REVOKED to the Ed25519 signed ledger.
    """
    policy = get_active_policy(db, community.id)
    pol_ver = f"v{policy.version}" if policy else "v0"
    pan_tribal = True
    if policy and isinstance(policy.policy_json, dict):
        pan_tribal = bool(
            policy.policy_json.get("certification_rules", {}).get("allow_pan_tribal_decertification", True)
        )

    certification.status = "decertified"
    certification.revocation_reason = reason

    ws_stmt = select(SecuredWorkspace).where(SecuredWorkspace.status == "active")
    if not pan_tribal:
        ws_stmt = ws_stmt.where(SecuredWorkspace.community_id == community.id)
    active_workspaces = list(db.scalars(ws_stmt).all())

    affected_workspace_ids: list[str] = []
    revoked_workspace_ids: list[str] = []
    for ws in active_workspaces:
        current_users = list(ws.approved_user_ids or [])
        if certification.subject_id in current_users:
            remaining = [uid for uid in current_users if uid != certification.subject_id]
            ws.approved_user_ids = remaining
            affected_workspace_ids.append(ws.id)
            if not remaining:
                ws.status = "revoked"
                revoked_workspace_ids.append(ws.id)

    agr_stmt = select(Agreement).where(Agreement.status == "executed")
    if not pan_tribal:
        agr_stmt = agr_stmt.where(Agreement.community_id == community.id)
    active_agreements = list(db.scalars(agr_stmt).all())

    affected_agreement_ids: list[str] = []
    for agr in active_agreements:
        current_users = list(agr.approved_user_ids or [])
        if certification.subject_id in current_users:
            remaining = [uid for uid in current_users if uid != certification.subject_id]
            agr.approved_user_ids = remaining
            affected_agreement_ids.append(agr.id)
            if not remaining and agr.agreement_type == "data_transfer_ownership_and_use":
                agr.status = "revoked"

    entry = append_ledger_entry(
        db,
        community_id=community.id,
        actor_id=actor_id,
        actor_name=actor_name,
        actor_role=actor_role,
        action_type="ACTOR_DECERTIFIED_AND_ACCESS_REVOKED",
        target_objects={
            "certification_id": certification.id,
            "subject_id": certification.subject_id,
            "subject_name": certification.subject_name,
            "subject_type": certification.subject_type,
            "affected_workspace_ids": affected_workspace_ids,
            "revoked_workspace_ids": revoked_workspace_ids,
            "affected_agreement_ids": affected_agreement_ids,
        },
        policy_version_id=pol_ver,
        rationale=reason,
    )
    db.flush()
    return {
        "certification_id": certification.id,
        "subject_id": certification.subject_id,
        "subject_name": certification.subject_name,
        "status": certification.status,
        "affected_workspace_ids": affected_workspace_ids,
        "revoked_workspace_ids": revoked_workspace_ids,
        "affected_agreement_ids": affected_agreement_ids,
        "ledger_entry_hash": entry.entry_hash,
    }
