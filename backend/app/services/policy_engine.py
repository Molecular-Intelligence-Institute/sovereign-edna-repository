from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Agreement,
    Community,
    CommunityPolicy,
    CulturalCertification,
    Dataset,
    ReferenceLibrary,
    ResearchProductRequest,
    Sample,
    SecuredWorkspace,
)
from app.schemas import ActorContext


# Seed policy template — stored as pure JSON data in PostgreSQL (`community_policies`) on community creation.
# Runtime evaluation ALWAYS reads from the database row so communities modify rules without code deploys.
SEED_DEFAULT_POLICY_JSON: dict[str, Any] = {
    "schema_version": "1.0",
    "default_deny": True,
    "participation_modes": {
        "storage_only": {
            "label": "Storage Only (No Research Access)",
            "description": "Virtual sovereign storage only (D4I Fig. 2 Community 5). Never listed in public catalogue, never harmonized, no research requests or exports permitted.",
            "allow_public_catalogue": False,
            "allow_research_requests": False,
            "allow_harmonization_if_opted_in": False,
            "allow_external_publishing": False,
        },
        "research_with_conditions": {
            "label": "Available for Research with Conditions",
            "description": "FAIRe metadata summary listed in catalogue (unless tier is Closed). External research requires 3-gate approval, executed agreement, and per-person workspace authorization.",
            "allow_public_catalogue": True,
            "allow_research_requests": True,
            "allow_harmonization_if_opted_in": True,
            "allow_external_publishing": True,
        },
        "available_broadly": {
            "label": "Available Broadly Under Standing Tribal Terms",
            "description": "Available for workspace research under standing community terms; raw download remains disabled and OBIS/GBIF releases still require community initiation + Gate 3 approval.",
            "allow_public_catalogue": True,
            "allow_research_requests": True,
            "allow_harmonization_if_opted_in": True,
            "allow_external_publishing": True,
        },
    },
    "tiers": {
        "closed": {
            "label": "Closed — Community Only",
            "plain_language_summary": "Only authorized members of our community can view this dataset. Hidden from outside researchers and public portals.",
            "discoverable_in_catalogue": False,
            "accepts_data_use_requests": False,
            "workspace_access_allowed": False,
            "workspace_view_form": "none",
            "raw_download_allowed": False,
            "allow_gate3_product_export": False,
            "allow_obis_gbif_publish": False,
            "export_transform": {
                "mode": "blocked",
                "strip_sample_ids": True,
                "aggregate_to_taxon_occurrence": True,
                "include_dna_sequence": False,
                "coarsen_dates_to_month": True,
            },
            "location_precision_workspace": "withheld",
            "location_precision_external": "withheld",
            "require_attribution_and_labels": True,
        },
        "request": {
            "label": "Request — Reviewed Research Access",
            "plain_language_summary": "Summary listed in catalogue. Outside researchers must complete all 3 approval gates and sign our Data Use Agreement to analyze data inside a download-disabled workspace.",
            "discoverable_in_catalogue": True,
            "accepts_data_use_requests": True,
            "workspace_access_allowed": True,
            "workspace_view_form": "sample_and_detection_tables",
            "raw_download_allowed": False,
            "allow_gate3_product_export": True,
            "allow_obis_gbif_publish": False,
            "export_transform": {
                "mode": "summary_statistics_only",
                "strip_sample_ids": True,
                "aggregate_to_taxon_occurrence": True,
                "include_dna_sequence": False,
                "coarsen_dates_to_month": False,
            },
            "location_precision_workspace": "1km_grid",
            "location_precision_external": "10km_grid",
            "require_attribution_and_labels": True,
        },
        "derived_only": {
            "label": "Derived Only — Aggregated or Coarsened Products",
            "plain_language_summary": "Aggregated species occurrences and coarsened maps may be shared or published after Gate 3 review; individual sample IDs, exact coordinates, and raw sequences are never exported.",
            "discoverable_in_catalogue": True,
            "accepts_data_use_requests": True,
            "workspace_access_allowed": True,
            "workspace_view_form": "aggregated_summary_only",
            "raw_download_allowed": False,
            "allow_gate3_product_export": True,
            "allow_obis_gbif_publish": True,
            "export_transform": {
                "mode": "aggregated_taxon_occurrence",
                "strip_sample_ids": True,
                "aggregate_to_taxon_occurrence": True,
                "include_dna_sequence": False,
                "coarsen_dates_to_month": True,
            },
            "location_precision_workspace": "10km_grid",
            "location_precision_external": "10km_grid",
            "require_attribution_and_labels": True,
        },
        "open_with_attribution": {
            "label": "Open with Attribution — Publishable with Labels",
            "plain_language_summary": "Eligible for community-initiated publishing to OBIS and GBIF (after Gate 3 product approval) with coarsened coordinates, community attribution, and Local Contexts TK/BC Labels.",
            "discoverable_in_catalogue": True,
            "accepts_data_use_requests": True,
            "workspace_access_allowed": True,
            "workspace_view_form": "sample_and_detection_tables",
            "raw_download_allowed": False,
            "allow_gate3_product_export": True,
            "allow_obis_gbif_publish": True,
            "export_transform": {
                "mode": "dwc_occurrence_with_dna_extension",
                "strip_sample_ids": False,
                "aggregate_to_taxon_occurrence": False,
                "include_dna_sequence": True,
                "coarsen_dates_to_month": False,
            },
            "location_precision_workspace": "1km_grid",
            "location_precision_external": "10km_grid",
            "require_attribution_and_labels": True,
        },
    },
    "culturally_sensitive_rules": {
        "exclude_from_obis_gbif": True,
        "workspace_location_precision": "watershed_centroid",
        "external_location_precision": "withheld",
        "redact_asv_sequence_externally": True,
        "information_withheld_statement": "Location and sequence details withheld by governing Tribal Nation to protect culturally sensitive waters or species (CARE Principles / TK Culturally Sensitive Label).",
    },
    "publishing_rules": {
        "require_community_initiation": True,
        "require_gate3_approval": True,
        "embed_local_contexts_in_eml_and_dynamic_properties": True,
        "require_indigenous_metadata_bundle": True,
    },
    "certification_rules": {
        "require_researcher_certification": True,
        "required_competency_count": 6,
        "allow_pan_tribal_decertification": True,
    },
    "reconsent_rules": {
        "require_reconsent_on_new_question": True,
        "require_reconfirmation_on_personnel_turnover": True,
        "block_workspace_while_pending": True,
    },
    "federated_governance_rules": {
        "require_all_territory_coconsents": True,
        "allow_interim_placeholder_governance": True,
        "pan_tribal_oversight_body_code": "PAN_TRIBAL_ROPU",
    },
    "privacy_guard_rules": {
        "block_human_dna_export": True,
        "redact_population_level_haplotypes": True,
        "human_dna_withheld_statement": "Human DNA sequences automatically quarantined and excluded per Indigenous data sovereignty policy.",
        "haplotype_withheld_statement": "Population-level haplotype sequence redacted externally to prevent local genetic variation disclosure.",
    },
    "benefit_sharing_rules": {
        "commercial_use_allowed": False,
        "bioprospecting_prohibited": True,
        "dsi_obligations_enabled": True,
        "required_tier": "non_monetary_capacity",
        "require_disclosure_on_gate3": True,
        "require_benefit_sharing_plan_on_gate2": True,
        "non_commercial_withheld_statement": (
            "Commercial bioprospecting, patenting, or monetization of Digital Sequence Information (DSI) "
            "is prohibited under governing community benefit-sharing policy (TK Non-Commercial / CARE Principles)."
        ),
    },
}


PRECISION_RANK = {
    "exact": 0,
    "1km_grid": 1,
    "10km_grid": 2,
    "watershed_centroid": 3,
    "withheld": 4,
}


@dataclass
class PolicyDecision:
    allowed: bool
    reason: str
    policy_version_id: str
    effective_tier: str = "closed"
    view_form: str = "none"
    location_precision: str = "withheld"
    raw_download_allowed: bool = False


def get_seed_policy_copy() -> dict[str, Any]:
    return deepcopy(SEED_DEFAULT_POLICY_JSON)


def validate_policy_document(policy_json: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required_top = [
        "schema_version",
        "default_deny",
        "participation_modes",
        "tiers",
        "culturally_sensitive_rules",
        "publishing_rules",
    ]
    for key in required_top:
        if key not in policy_json:
            errors.append(f"Missing required top-level key '{key}'.")
    if policy_json.get("default_deny") is not True:
        errors.append("'default_deny' must be true (deny-by-default invariant).")
    tiers = policy_json.get("tiers", {})
    if not isinstance(tiers, dict) or not tiers:
        errors.append("'tiers' must define at least one consent tier.")
    else:
        for tier_code, rule in tiers.items():
            if rule.get("raw_download_allowed") is not False:
                errors.append(
                    f"Tier '{tier_code}' cannot set raw_download_allowed=true (D4I invariant: researchers never download raw data)."
                )
    pub = policy_json.get("publishing_rules", {})
    if pub.get("require_community_initiation") is not True or pub.get("require_gate3_approval") is not True:
        errors.append(
            "publishing_rules must keep require_community_initiation=true and require_gate3_approval=true."
        )
    bs = policy_json.get("benefit_sharing_rules")
    if bs is not None:
        if not isinstance(bs, dict):
            errors.append("'benefit_sharing_rules' must be an object.")
        else:
            valid_tiers = {"none", "non_monetary_capacity", "milestone_and_royalty"}
            req_tier = bs.get("required_tier", "non_monetary_capacity")
            if req_tier not in valid_tiers:
                errors.append(
                    f"benefit_sharing_rules.required_tier '{req_tier}' must be one of {sorted(valid_tiers)}."
                )
            if not isinstance(bs.get("commercial_use_allowed", False), bool):
                errors.append("benefit_sharing_rules.commercial_use_allowed must be a boolean.")
    return errors


def get_active_policy(db: Session, community_id: str) -> CommunityPolicy | None:
    return db.scalar(
        select(CommunityPolicy)
        .where(CommunityPolicy.community_id == community_id, CommunityPolicy.is_active.is_(True))
        .order_by(CommunityPolicy.version.desc())
        .limit(1)
    )


def is_community_member(actor: ActorContext | None, community_id: str) -> bool:
    if actor is None:
        return False
    if actor.community_id != community_id:
        return False
    return bool({"data_steward", "tribal_decision_maker", "viewer"} & set(actor.roles))


def is_community_steward_or_leader(actor: ActorContext | None, community_id: str) -> bool:
    if actor is None or actor.community_id != community_id:
        return False
    return bool({"data_steward", "tribal_decision_maker"} & set(actor.roles))


def coarser_precision(p1: str, p2: str) -> str:
    return p1 if PRECISION_RANK.get(p1, 4) >= PRECISION_RANK.get(p2, 4) else p2


def evaluate_catalogue_visibility(
    *,
    community: Community,
    dataset: Dataset,
    policy: CommunityPolicy | None,
) -> PolicyDecision:
    if policy is None:
        return PolicyDecision(False, "Denied by default: no active policy found for community.", "none")
    version_tag = f"v{policy.version}"
    doc = policy.policy_json

    if dataset.status != "active":
        return PolicyDecision(False, f"Dataset status is '{dataset.status}'.", version_tag, dataset.default_consent_tier)

    mode_rule = doc.get("participation_modes", {}).get(community.participation_mode)
    if not mode_rule or not mode_rule.get("allow_public_catalogue", False):
        return PolicyDecision(
            False,
            f"Community mode '{community.participation_mode}' disables public catalogue listing.",
            version_tag,
            dataset.default_consent_tier,
        )

    tier_rule = doc.get("tiers", {}).get(dataset.default_consent_tier)
    if not tier_rule or not tier_rule.get("discoverable_in_catalogue", False):
        return PolicyDecision(
            False,
            f"Consent tier '{dataset.default_consent_tier}' is hidden from public/researcher catalogue.",
            version_tag,
            dataset.default_consent_tier,
        )

    ext_prec = dataset.external_precision_override or tier_rule.get("location_precision_external", "withheld")
    return PolicyDecision(
        True,
        "Permitted for public FAIRe metadata summary catalogue.",
        version_tag,
        effective_tier=dataset.default_consent_tier,
        view_form="catalogue_metadata_summary",
        location_precision=ext_prec,
        raw_download_allowed=False,
    )


def _evaluate_certification_requirement(
    certification: CulturalCertification | None,
    doc: dict[str, Any],
) -> tuple[bool, str]:
    cert_rules = doc.get("certification_rules", {})
    if not cert_rules.get("require_researcher_certification", True):
        return True, ""
    required_count = int(cert_rules.get("required_competency_count", 6))
    if certification is None:
        return (
            False,
            "Denied (Cultural Competency Certification): researcher holds no active cultural competency certification.",
        )
    if certification.status != "active":
        return (
            False,
            f"Denied (Cultural Competency Certification): certification status is '{certification.status}'.",
        )
    if certification.expires_at is not None:
        expires = (
            certification.expires_at
            if certification.expires_at.tzinfo is not None
            else certification.expires_at.replace(tzinfo=timezone.utc)
        )
        if expires < datetime.now(timezone.utc):
            return (
                False,
                "Denied (Cultural Competency Certification): cultural competency certification has expired.",
            )
    verified_count = len(certification.competencies_verified or [])
    if verified_count < required_count:
        return (
            False,
            f"Denied (Cultural Competency Certification): only {verified_count}/{required_count} required cultural competencies verified.",
        )
    return True, ""


def evaluate_dataset_read(
    *,
    actor: ActorContext | None,
    community: Community,
    dataset: Dataset,
    policy: CommunityPolicy | None,
    workspace: SecuredWorkspace | None = None,
    agreement: Agreement | None = None,
    attempt_raw_download: bool = False,
    certification: CulturalCertification | None = None,
    enforce_certification: bool = False,
    has_pending_reconsent: bool = False,
    unapproved_territory_names: list[str] | None = None,
) -> PolicyDecision:
    if policy is None:
        return PolicyDecision(False, "Denied by default: no active community policy.", "none")
    version_tag = f"v{policy.version}"
    doc = policy.policy_json

    if actor is None:
        return PolicyDecision(
            False,
            "Denied by default: unauthenticated callers may only view public catalogue metadata summaries.",
            version_tag,
            dataset.default_consent_tier,
        )

    # Governing community stewards, decision makers, and community viewers can inspect their own data
    if is_community_member(actor, community.id):
        if attempt_raw_download and "viewer" in actor.roles and not is_community_steward_or_leader(actor, community.id):
            return PolicyDecision(
                False,
                "Denied: community viewer role cannot download raw files without Data Steward role.",
                version_tag,
                dataset.default_consent_tier,
            )
        return PolicyDecision(
            True,
            "Authorized governing community member internal access.",
            version_tag,
            effective_tier=dataset.default_consent_tier,
            view_form="community_full_sovereign_view",
            location_precision="exact",
            raw_download_allowed=is_community_steward_or_leader(actor, community.id),
        )

    # Outside of governing community members: D4I strictly forbids raw download
    if attempt_raw_download:
        return PolicyDecision(
            False,
            "Denied (D4I Invariant): Researchers never receive or download raw eDNA files; analysis occurs only in secured workspaces.",
            version_tag,
            dataset.default_consent_tier,
        )

    if dataset.status != "active":
        return PolicyDecision(
            False,
            f"Denied: dataset is '{dataset.status}' by governing community decision.",
            version_tag,
            dataset.default_consent_tier,
        )

    mode_rule = doc.get("participation_modes", {}).get(community.participation_mode)
    if not mode_rule or not mode_rule.get("allow_research_requests", False):
        return PolicyDecision(
            False,
            f"Denied: community participation mode '{community.participation_mode}' prohibits research access.",
            version_tag,
            dataset.default_consent_tier,
        )

    tier_rule = doc.get("tiers", {}).get(dataset.default_consent_tier)
    if not tier_rule or not tier_rule.get("workspace_access_allowed", False):
        return PolicyDecision(
            False,
            f"Denied: dataset consent tier '{dataset.default_consent_tier}' prohibits external workspace access.",
            version_tag,
            dataset.default_consent_tier,
        )

    if workspace is None or workspace.status != "active" or dataset.id not in (workspace.dataset_ids or []):
        return PolicyDecision(
            False,
            "Denied: external access requires an active Gate-2 approved Secured Workspace preloaded with this dataset.",
            version_tag,
            dataset.default_consent_tier,
        )

    if actor.user_id not in (workspace.approved_user_ids or []):
        return PolicyDecision(
            False,
            f"Denied (Per-Person Workspace Control): user '{actor.username}' is not on the approved person list for workspace '{workspace.workspace_name}'.",
            version_tag,
            dataset.default_consent_tier,
        )

    if (
        agreement is None
        or agreement.status != "executed"
        or agreement.agreement_type != "data_transfer_ownership_and_use"
        or actor.user_id not in (agreement.approved_user_ids or [])
    ):
        return PolicyDecision(
            False,
            "Denied: missing executed 'data_transfer_ownership_and_use' agreement authorizing this individual.",
            version_tag,
            dataset.default_consent_tier,
        )

    if enforce_certification or certification is not None:
        cert_ok, cert_reason = _evaluate_certification_requirement(certification, doc)
        if not cert_ok:
            return PolicyDecision(
                False,
                cert_reason,
                version_tag,
                dataset.default_consent_tier,
            )

    reconsent_rules = doc.get("reconsent_rules", {})
    if has_pending_reconsent and reconsent_rules.get("block_workspace_while_pending", True):
        return PolicyDecision(
            False,
            "Denied (Explicit Re-Consent Required): workspace access is paused pending community re-consent for secondary use or personnel turnover.",
            version_tag,
            dataset.default_consent_tier,
        )

    fed_rules = doc.get("federated_governance_rules", {})
    if unapproved_territory_names and fed_rules.get("require_all_territory_coconsents", True):
        missing_str = ", ".join(unapproved_territory_names)
        return PolicyDecision(
            False,
            f"Denied (Multi-Territory Co-Consent): dataset spans overlapping territories awaiting co-consent approval from: {missing_str}.",
            version_tag,
            dataset.default_consent_tier,
        )

    ws_precision = tier_rule.get("location_precision_workspace", "10km_grid")
    return PolicyDecision(
        True,
        f"Permitted inside Secured Workspace '{workspace.workspace_name}' under executed Agreement '{agreement.title}' (download disabled).",
        version_tag,
        effective_tier=dataset.default_consent_tier,
        view_form=tier_rule.get("workspace_view_form", "aggregated_summary_only"),
        location_precision=ws_precision,
        raw_download_allowed=False,
    )


def evaluate_reference_library_access(
    *,
    actor: ActorContext | None,
    community: Community,
    library: ReferenceLibrary,
    policy: CommunityPolicy | None,
    workspace: SecuredWorkspace | None = None,
    certification: CulturalCertification | None = None,
) -> PolicyDecision:
    if policy is None:
        return PolicyDecision(False, "Denied by default: no active community policy.", "none")
    version_tag = f"v{policy.version}"
    doc = policy.policy_json

    if actor is None:
        return PolicyDecision(
            False,
            "Denied by default: authentication required for governed reference libraries.",
            version_tag,
            library.consent_tier,
        )

    if is_community_member(actor, community.id):
        return PolicyDecision(
            True,
            "Authorized governing community member access to sovereign reference library.",
            version_tag,
            effective_tier=library.consent_tier,
            view_form="community_full_reference_library",
            location_precision="exact",
            raw_download_allowed=is_community_steward_or_leader(actor, community.id),
        )

    if library.status != "active":
        return PolicyDecision(
            False,
            f"Denied: governed reference library '{library.name}' status is '{library.status}'.",
            version_tag,
            library.consent_tier,
        )

    if (
        workspace is None
        or workspace.status != "active"
        or workspace.id not in (library.approved_workspace_ids or [])
    ):
        return PolicyDecision(
            False,
            f"Denied: external access to governed reference library '{library.name}' requires an active Secured Workspace explicitly authorized for this library.",
            version_tag,
            library.consent_tier,
        )

    if actor.user_id not in (workspace.approved_user_ids or []):
        return PolicyDecision(
            False,
            f"Denied (Per-Person Workspace Control): user '{actor.username}' is not on the approved person list for workspace '{workspace.workspace_name}'.",
            version_tag,
            library.consent_tier,
        )

    cert_ok, cert_reason = _evaluate_certification_requirement(certification, doc)
    if not cert_ok:
        return PolicyDecision(
            False,
            cert_reason,
            version_tag,
            library.consent_tier,
        )

    return PolicyDecision(
        True,
        f"Permitted walled-garden access to reference library '{library.name}' inside active workspace '{workspace.workspace_name}' (download disabled).",
        version_tag,
        effective_tier=library.consent_tier,
        view_form="walled_garden_reference_matching",
        location_precision="withheld",
        raw_download_allowed=False,
    )


def evaluate_obis_gbif_publish(
    *,
    community: Community,
    dataset: Dataset,
    policy: CommunityPolicy | None,
    product_request: ResearchProductRequest | None,
) -> PolicyDecision:
    if policy is None:
        return PolicyDecision(False, "Denied by default: no active community policy.", "none")
    version_tag = f"v{policy.version}"
    doc = policy.policy_json

    if dataset.status != "active":
        return PolicyDecision(False, f"Denied: dataset status is '{dataset.status}'.", version_tag, dataset.default_consent_tier)

    mode_rule = doc.get("participation_modes", {}).get(community.participation_mode)
    if not mode_rule or not mode_rule.get("allow_external_publishing", False):
        return PolicyDecision(
            False,
            f"Denied: community mode '{community.participation_mode}' prohibits external biodiversity publishing.",
            version_tag,
            dataset.default_consent_tier,
        )

    tier_rule = doc.get("tiers", {}).get(dataset.default_consent_tier)
    if not tier_rule or not tier_rule.get("allow_obis_gbif_publish", False):
        return PolicyDecision(
            False,
            f"Denied: consent tier '{dataset.default_consent_tier}' does not permit OBIS/GBIF publishing.",
            version_tag,
            dataset.default_consent_tier,
        )

    pub_rules = doc.get("publishing_rules", {})
    if product_request is None:
        return PolicyDecision(
            False,
            "Denied: OBIS/GBIF publishing requires a Gate 3 Research Product Request.",
            version_tag,
            dataset.default_consent_tier,
        )

    if pub_rules.get("require_community_initiation", True) and not product_request.initiated_by_community:
        return PolicyDecision(
            False,
            "Denied: only the governing community may initiate an OBIS/GBIF release.",
            version_tag,
            dataset.default_consent_tier,
        )

    if pub_rules.get("require_gate3_approval", True) and product_request.status != "approved":
        return PolicyDecision(
            False,
            f"Denied: Gate 3 Research Product Request status is '{product_request.status}' (must be 'approved' by DAUC and governing Tribal Nation).",
            version_tag,
            dataset.default_consent_tier,
        )

    ext_precision = dataset.external_precision_override or tier_rule.get("location_precision_external", "10km_grid")
    return PolicyDecision(
        True,
        "Approved for OBIS/GBIF Darwin Core Archive generation with policy tier transforms and TK/BC Labels.",
        version_tag,
        effective_tier=dataset.default_consent_tier,
        view_form=tier_rule.get("export_transform", {}).get("mode", "aggregated_taxon_occurrence"),
        location_precision=ext_precision,
        raw_download_allowed=False,
    )


def evaluate_benefit_sharing_gate(
    *,
    policy: CommunityPolicy | None,
    gate: str,  # "GATE_2" | "GATE_3"
    commercial_use_intended: bool = False,
    dsi_sequence_derived: bool = False,
    benefit_sharing_tier: str = "non_monetary_capacity",
    commercialization_disclosure: str | None = None,
    is_community_initiated: bool = False,
) -> PolicyDecision:
    if policy is None:
        return PolicyDecision(False, "Denied by default: no active community policy.", "none")
    version_tag = f"v{policy.version}"
    bs = policy.policy_json.get("benefit_sharing_rules", {})

    commercial_allowed = bool(bs.get("commercial_use_allowed", False))
    bioprospecting_prohibited = bool(bs.get("bioprospecting_prohibited", True))
    required_tier = bs.get("required_tier", "non_monetary_capacity")
    require_disclosure_gate3 = bool(bs.get("require_disclosure_on_gate3", True))

    valid_disclosures = {"non_commercial_only", "commercial_intent_disclosed"}
    if gate == "GATE_3" and require_disclosure_gate3 and not is_community_initiated:
        if not commercialization_disclosure or commercialization_disclosure not in valid_disclosures:
            return PolicyDecision(
                False,
                "Denied (Benefit-Sharing Disclosure Required): Gate 3 product requests must declare commercialization_disclosure as 'non_commercial_only' or 'commercial_intent_disclosed'.",
                version_tag,
            )

    declared_commercial = commercial_use_intended or (commercialization_disclosure == "commercial_intent_disclosed")
    if declared_commercial and (not commercial_allowed or (dsi_sequence_derived and bioprospecting_prohibited)):
        return PolicyDecision(
            False,
            bs.get(
                "non_commercial_withheld_statement",
                "Denied (Benefit-Sharing Policy): commercial or bioprospecting use of community data/DSI is prohibited.",
            ),
            version_tag,
        )

    tier_rank = {"none": 0, "non_monetary_capacity": 1, "milestone_and_royalty": 2}
    if declared_commercial and required_tier == "milestone_and_royalty":
        if tier_rank.get(benefit_sharing_tier, 0) < tier_rank["milestone_and_royalty"]:
            return PolicyDecision(
                False,
                "Denied (Benefit-Sharing Tier): commercial use under current community policy requires 'milestone_and_royalty' benefit-sharing tier.",
                version_tag,
            )

    return PolicyDecision(
        True,
        f"Benefit-sharing policy checks passed ({gate}, tier='{benefit_sharing_tier}').",
        version_tag,
    )


def apply_spatial_precision(
    *,
    sample: Sample,
    community: Community,
    dataset: Dataset,
    policy_json: dict[str, Any],
    context: str,  # "community_internal" | "workspace" | "external"
) -> dict[str, Any]:
    if context == "community_internal":
        return {
            "applied_precision": "exact",
            "decimalLatitude": sample.decimal_latitude,
            "decimalLongitude": sample.decimal_longitude,
            "coordinateUncertaintyInMeters": sample.coordinate_uncertainty_in_meters,
            "dataGeneralizations": sample.data_generalization or "",
            "informationWithheld": sample.information_withheld or "",
            "effective_tier": sample.consent_tier_override or dataset.default_consent_tier,
        }

    effective_tier = sample.consent_tier_override or dataset.default_consent_tier
    tier_rule = policy_json.get("tiers", {}).get(effective_tier, {})

    if context == "workspace":
        base_prec = tier_rule.get("location_precision_workspace", "10km_grid")
    else:
        base_prec = dataset.external_precision_override or tier_rule.get("location_precision_external", "withheld")

    if sample.location_precision_override:
        base_prec = coarser_precision(base_prec, sample.location_precision_override)

    cs_rules = policy_json.get("culturally_sensitive_rules", {})
    if sample.culturally_sensitive:
        cs_prec = (
            cs_rules.get("workspace_location_precision", "watershed_centroid")
            if context == "workspace"
            else cs_rules.get("external_location_precision", "withheld")
        )
        base_prec = coarser_precision(base_prec, cs_prec)

    if effective_tier == "closed":
        base_prec = "withheld"

    if base_prec == "exact":
        return {
            "applied_precision": "exact",
            "decimalLatitude": sample.decimal_latitude,
            "decimalLongitude": sample.decimal_longitude,
            "coordinateUncertaintyInMeters": sample.coordinate_uncertainty_in_meters,
            "dataGeneralizations": sample.data_generalization or "",
            "informationWithheld": sample.information_withheld or "",
            "effective_tier": effective_tier,
        }
    if base_prec == "1km_grid":
        return {
            "applied_precision": "1km_grid",
            "decimalLatitude": round(sample.decimal_latitude, 2),
            "decimalLongitude": round(sample.decimal_longitude, 2),
            "coordinateUncertaintyInMeters": 1100.0,
            "dataGeneralizations": "Coordinates generalized to 0.01 degree (~1 km) grid per governing Tribal Nation data policy.",
            "informationWithheld": sample.information_withheld
            or "Exact sampling site coordinates withheld under Tribal data sovereignty policy.",
            "effective_tier": effective_tier,
        }
    if base_prec == "10km_grid":
        return {
            "applied_precision": "10km_grid",
            "decimalLatitude": round(sample.decimal_latitude, 1),
            "decimalLongitude": round(sample.decimal_longitude, 1),
            "coordinateUncertaintyInMeters": 11000.0,
            "dataGeneralizations": "Coordinates generalized to 0.1 degree (~10 km) grid per governing Tribal Nation data policy.",
            "informationWithheld": sample.information_withheld
            or "Exact sampling site coordinates and micro-habitat identifiers withheld under Tribal data sovereignty policy.",
            "effective_tier": effective_tier,
        }
    if base_prec == "watershed_centroid":
        return {
            "applied_precision": "watershed_centroid",
            "decimalLatitude": round(community.watershed_centroid_lat, 3),
            "decimalLongitude": round(community.watershed_centroid_lon, 3),
            "coordinateUncertaintyInMeters": 25000.0,
            "dataGeneralizations": "Coordinates generalized to watershed centroid per governing Tribal Nation data policy.",
            "informationWithheld": cs_rules.get(
                "information_withheld_statement",
                "Site-specific coordinates withheld to protect culturally significant waters.",
            ),
            "effective_tier": effective_tier,
        }

    return {
        "applied_precision": "withheld",
        "decimalLatitude": None,
        "decimalLongitude": None,
        "coordinateUncertaintyInMeters": None,
        "dataGeneralizations": "Spatial coordinates withheld.",
        "informationWithheld": cs_rules.get(
            "information_withheld_statement",
            "Location withheld by governing Tribal Nation to protect culturally sensitive site or species.",
        ),
        "effective_tier": effective_tier,
    }
