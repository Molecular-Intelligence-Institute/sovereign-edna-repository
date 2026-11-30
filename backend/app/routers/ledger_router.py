import json
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_actor
from app.database import get_db
from app.models import Community, LedgerEntry
from app.schemas import ActorContext
from app.services.ledger import (
    export_ledger_bundle,
    generate_audit_pdf,
    serialize_ledger_entry,
    verify_db_ledger,
)

router = APIRouter()


@router.get("/api/ledger")
def list_ledger_entries(
    action_type: str | None = Query(default=None),
    search: str | None = Query(default=None),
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
    if not (governance_roles & set(actor.roles)):
        raise HTTPException(status_code=403, detail="Ledger inspection requires community or governance role.")

    verification = verify_db_ledger(db)
    rows = list(db.scalars(select(LedgerEntry).order_by(LedgerEntry.sequence_id.desc())).all())
    serialized = [serialize_ledger_entry(r) for r in rows]

    if action_type:
        serialized = [e for e in serialized if e["action_type"] == action_type]
    if search:
        q = search.lower()
        serialized = [
            e
            for e in serialized
            if q in e["action_type"].lower()
            or q in e["actor_name"].lower()
            or q in e["rationale"].lower()
            or q in json.dumps(e["target_objects"]).lower()
        ]

    distinct_actions = sorted({r.action_type for r in rows})
    return {
        "verification": verification,
        "distinct_action_types": distinct_actions,
        "entries": serialized,
    }


@router.get("/api/ledger/verify")
def verify_ledger_endpoint(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    return verify_db_ledger(db)


@router.get("/api/ledger/export.json")
def export_ledger_json_endpoint(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.scalar(select(Community).limit(1))
    bundle = export_ledger_bundle(db, community_name=comm.name if comm else "Sovereign eDNA Repository")
    return Response(
        content=json.dumps(bundle, indent=2).encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="sovereign_edna_signed_ledger.json"'},
    )


@router.get("/api/ledger/export.pdf")
def export_ledger_pdf_endpoint(
    db: Session = Depends(get_db),
    actor: ActorContext = Depends(require_actor),
):
    comm = db.scalar(select(Community).limit(1))
    bundle = export_ledger_bundle(db, community_name=comm.name if comm else "Sovereign eDNA Repository")
    pdf_bytes = generate_audit_pdf(bundle)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="sovereign_edna_audit_report.pdf"'},
    )
