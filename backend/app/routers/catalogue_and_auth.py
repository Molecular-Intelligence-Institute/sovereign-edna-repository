from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_optional_actor
from app.config import get_settings
from app.database import get_db
from app.models import Community, Dataset, Detection, GovernanceBody, PublishedRelease, Sample, UserAccount
from app.schemas import ActorContext
from app.seed import LOCAL_CONTEXTS_CATALOG
from app.services.policy_engine import evaluate_catalogue_visibility, get_active_policy

router = APIRouter()


@router.get("/api/health")
def health_check():
    return {
        "status": "ok",
        "service": "sovereign-edna-repository-poc",
        "reference_implementation_unadopted": True,
    }


@router.get("/api/auth/config")
def get_auth_config(
    db: Session = Depends(get_db),
    actor: ActorContext | None = Depends(get_optional_actor),
):
    settings = get_settings()
    personas = list(db.scalars(select(UserAccount).order_by(UserAccount.username.asc())).all())
    bodies = list(db.scalars(select(GovernanceBody)).all())
    return {
        "keycloak": {
            "url": settings.keycloak_public_url,
            "realm": settings.keycloak_realm,
            "client_id": settings.keycloak_client_id,
            "google_idp_alias": "google",
        },
        "demo_persona_headers_enabled": settings.enable_demo_persona_headers,
        "current_actor": actor.model_dump() if actor else None,
        "personas": [
            {
                "id": u.id,
                "username": u.username,
                "display_name": u.display_name,
                "organization": u.organization,
                "research_group": u.research_group,
                "community_id": u.community_id,
                "roles": u.roles,
            }
            for u in personas
        ],
        "governance_bodies": [
            {
                "code": b.code,
                "name": b.name,
                "body_type": b.body_type,
                "has_voting_privilege": b.has_voting_privilege,
                "description": b.description,
            }
            for b in bodies
        ],
    }


@router.get("/api/local-contexts/labels")
def list_local_contexts_labels():
    return {"labels": LOCAL_CONTEXTS_CATALOG}


@router.get("/api/public/catalogue")
def get_public_catalogue(db: Session = Depends(get_db)):
    """
    Mirrors D4I Fig. 2 Public Website:
    Provides a lay overview and lists ONLY datasets available for research with:
      - number of elements (samples & taxon detections),
      - the FAIRe metadata field names that describe the dataset,
      - how the data were collected,
      - sovereignty & Local Contexts labels.
    Nothing else (no coordinates, no sample IDs, no raw detections) is public.
    """
    communities = {c.id: c for c in db.scalars(select(Community)).all()}
    datasets = list(db.scalars(select(Dataset).order_by(Dataset.created_at.asc())).all())

    catalogue_items = []
    for ds in datasets:
        comm = communities.get(ds.community_id)
        if comm is None:
            continue
        pol = get_active_policy(db, comm.id)
        decision = evaluate_catalogue_visibility(community=comm, dataset=ds, policy=pol)
        if not decision.allowed:
            continue

        sample_count = db.scalar(select(func.count(Sample.id)).where(Sample.dataset_id == ds.id)) or 0
        detection_count = db.scalar(select(func.count(Detection.id)).where(Detection.dataset_id == ds.id)) or 0
        active_pubs = list(
            db.scalars(
                select(PublishedRelease).where(
                    PublishedRelease.dataset_id == ds.id,
                    PublishedRelease.status == "published",
                )
            ).all()
        )
        proj = ds.faire_project_metadata or {}
        catalogue_items.append(
            {
                "dataset_id": ds.id,
                "project_id": ds.project_id,
                "title": ds.title,
                "plain_summary": ds.plain_summary,
                "ecosystem_type": ds.ecosystem_type,
                "governing_community": {
                    "id": comm.id,
                    "name": comm.name,
                    "is_fictional_seed": comm.is_fictional_seed,
                    "participation_mode": comm.participation_mode,
                },
                "consent_tier": ds.default_consent_tier,
                "sovereignty_label": ds.sovereignty_label,
                "tk_bc_labels": ds.tk_bc_labels,
                "element_counts": {
                    "samples": sample_count,
                    "detections": detection_count,
                },
                "target_marker": proj.get("target_gene", ""),
                "assay_name": proj.get("assay_name", ""),
                "faire_metadata_fields_described": ds.faire_field_names,
                "how_collected": ds.collection_summary,
                "zone_state": ds.zone_state,
                "published_portals": [p.target_portal for p in active_pubs],
            }
        )

    return {
        "disclaimer": (
            "Un-adopted Reference Proof of Concept: No Tribal Nation has adopted this software. "
            "All governance rules, consent tiers, and the seed Tidelands community are fictional placeholders "
            "intended to be co-designed with a governing community."
        ),
        "lay_overview": (
            "Environmental DNA (eDNA) samples from water and sediment remain under the jurisdiction of the "
            "governing community. Public visitors see only dataset summaries, element counts, FAIRe metadata "
            "field descriptions, and collection methods. Approved researchers work inside download-disabled "
            "virtual workspaces after completing a three-gate governance review."
        ),
        "datasets": catalogue_items,
    }


@router.get("/api/federation/catalogue")
def get_federated_catalogue(db: Session = Depends(get_db)):
    """
    Federated discovery endpoint (D4I Box 2):
    Data stays in each community's own deployment; a shared access point lists ONLY
    datasets from communities that explicitly opted into federated listing.
    """
    base = get_public_catalogue(db)
    communities = {c.id: c for c in db.scalars(select(Community)).all()}
    federated_items = [
        item
        for item in base["datasets"]
        if communities[item["governing_community"]["id"]].federated_listing_enabled
    ]
    return {
        "federation_protocol": "sovereign-edna-federated-index-v1",
        "data_residency": "All raw and harmonized eDNA records remain inside each community's self-hosted node.",
        "listed_dataset_count": len(federated_items),
        "datasets": federated_items,
    }
