from datetime import datetime, timezone
import json
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Community, Dataset, Detection, Sample
from app.services.ledger import append_ledger_entry
from app.services.policy_engine import get_active_policy
from app.services.storage import ObjectStore


def harmonize_dataset_into_zone(
    db: Session,
    *,
    community: Community,
    dataset: Dataset,
    actor_id: str,
    actor_name: str,
    actor_role: str,
    store: ObjectStore | None = None,
) -> dict[str, Any]:
    """
    Mirrors D4I Fig. 2 'Harmonization and analysis workspace':
    Only runs when community.participation_mode != 'storage_only' AND community.harmonization_opt_in is True.
    Writes standardized FAIRe + Darwin Core harmonized JSON/TSV tables into
    `communities/{slug}/harmonized/{project_id}_harmonized.json`.
    """
    policy = get_active_policy(db, community.id)
    pol_ver = f"v{policy.version}" if policy else "v0"

    if community.participation_mode == "storage_only" or not community.harmonization_opt_in:
        append_ledger_entry(
            db,
            community_id=community.id,
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            action_type="HARMONIZATION_DENIED",
            target_objects={"dataset_id": dataset.id, "project_id": dataset.project_id},
            policy_version_id=pol_ver,
            rationale="Community has not opted into harmonization or is in storage_only mode.",
        )
        db.flush()
        raise PermissionError(
            "Harmonization denied: governing community must opt into harmonization and not be in 'storage_only' mode."
        )

    samples = list(db.scalars(select(Sample).where(Sample.dataset_id == dataset.id)).all())
    detections = list(db.scalars(select(Detection).where(Detection.dataset_id == dataset.id)).all())

    harmonized_payload = {
        "harmonized_at_utc": datetime.now(timezone.utc).isoformat(),
        "standard": "FAIRe-NOAA-1.0.2 + DarwinCore-DNADerivedData",
        "project_id": dataset.project_id,
        "community_slug": community.slug,
        "sample_count": len(samples),
        "detection_count": len(detections),
        "distinct_taxa": sorted({d.scientific_name for d in detections}),
        "samples": [
            {
                "samp_name": s.samp_name,
                "eventDate": s.event_date,
                "habitat": s.habitat,
                "env_broad_scale": s.env_broad_scale,
                "env_local_scale": s.env_local_scale,
                "env_medium": s.env_medium,
                "target_gene": s.target_gene,
                "culturally_sensitive": s.culturally_sensitive,
            }
            for s in samples
        ],
    }

    store = store or ObjectStore()
    h_key = ObjectStore.build_community_key(
        community.slug, "harmonized", f"{dataset.project_id}_harmonized.json"
    )
    uri = store.put_bytes(
        h_key,
        json.dumps(harmonized_payload, indent=2).encode("utf-8"),
        content_type="application/json",
    )
    dataset.zone_state = "raw_and_harmonized"
    dataset.harmonized_storage_key = uri

    entry = append_ledger_entry(
        db,
        community_id=community.id,
        actor_id=actor_id,
        actor_name=actor_name,
        actor_role=actor_role,
        action_type="DATASET_HARMONIZED",
        target_objects={
            "dataset_id": dataset.id,
            "project_id": dataset.project_id,
            "harmonized_storage_key": uri,
            "sample_count": len(samples),
            "detection_count": len(detections),
        },
        policy_version_id=pol_ver,
        rationale="Dataset harmonized in dedicated workspace per community opt-in agreement.",
    )
    db.flush()
    return {
        "dataset_id": dataset.id,
        "zone_state": dataset.zone_state,
        "harmonized_storage_key": uri,
        "distinct_taxa_count": len(harmonized_payload["distinct_taxa"]),
        "ledger_entry_hash": entry.entry_hash,
    }
