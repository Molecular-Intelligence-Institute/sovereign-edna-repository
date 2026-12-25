from datetime import datetime, timezone
import uuid
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Community(Base):
    __tablename__ = "communities"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    is_fictional_seed: Mapped[bool] = mapped_column(Boolean, default=True)
    territory_description: Mapped[str] = mapped_column(Text, default="")
    watershed_name: Mapped[str] = mapped_column(String(200), default="")
    watershed_centroid_lat: Mapped[float] = mapped_column(Float, default=47.08)
    watershed_centroid_lon: Mapped[float] = mapped_column(Float, default=-122.70)

    # D4I Fig. 2 three participation modes:
    # "storage_only" | "research_with_conditions" | "available_broadly"
    participation_mode: Mapped[str] = mapped_column(String(40), default="research_with_conditions")
    harmonization_opt_in: Mapped[bool] = mapped_column(Boolean, default=True)
    federated_listing_enabled: Mapped[bool] = mapped_column(Boolean, default=True)

    local_contexts_project_id: Mapped[str] = mapped_column(String(120), default="")
    local_contexts_hub_url: Mapped[str] = mapped_column(String(300), default="")
    indigenous_authority_statement: Mapped[str] = mapped_column(Text, default="")
    custodian_contact: Mapped[str] = mapped_column(String(200), default="")

    # Adams et al. (2026) Two-Tier Federated & Interim Placeholder Governance
    governance_tier: Mapped[str] = mapped_column(String(40), default="local_hapori")
    interim_governance_active: Mapped[bool] = mapped_column(Boolean, default=False)
    interim_governance_body_code: Mapped[str | None] = mapped_column(String(80), nullable=True, default=None)
    overlapping_territory_community_ids: Mapped[list] = mapped_column(JSON, default=list)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class GovernanceBody(Base):
    __tablename__ = "governance_bodies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    # "coordinator" | "voting_committee" | "advisory_group" | "sovereign_authority"
    body_type: Mapped[str] = mapped_column(String(40))
    has_voting_privilege: Mapped[bool] = mapped_column(Boolean, default=False)
    community_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("communities.id"), nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")


class UserAccount(Base):
    __tablename__ = "user_accounts"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(200))
    organization: Mapped[str] = mapped_column(String(200), default="")
    research_group: Mapped[str | None] = mapped_column(String(100), nullable=True)
    community_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("communities.id"), nullable=True)
    # JSON list of roles: e.g. ["data_steward", "tribal_decision_maker"], ["program_coordinator"],
    # ["dauc_member"], ["tcec_member"], ["dag_advisor"], ["tag_advisor"], ["researcher"], ["viewer"]
    roles: Mapped[list] = mapped_column(JSON, default=list)


class CommunityPolicy(Base):
    __tablename__ = "community_policies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    policy_json: Mapped[dict] = mapped_column(JSON)
    rationale: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Agreement(Base):
    __tablename__ = "agreements"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    # Three D4I agreement types:
    # "data_upload_and_storage" | "interconnectivity_security" | "data_transfer_ownership_and_use"
    agreement_type: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(240))
    # "draft" | "in_progress" | "executed" | "expired" | "revoked"
    status: Mapped[str] = mapped_column(String(40), default="executed")
    counterparty_name: Mapped[str] = mapped_column(String(200), default="")
    research_group_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # Per-person approved IDs (D4I Fig. 2: "One person was approved access")
    approved_user_ids: Mapped[list] = mapped_column(JSON, default=list)
    dataset_ids: Mapped[list] = mapped_column(JSON, default=list)
    terms_json: Mapped[dict] = mapped_column(JSON, default=dict)
    storage_key: Mapped[str] = mapped_column(String(300), default="")
    signed_by_community: Mapped[str] = mapped_column(String(200), default="")
    signed_by_counterparty: Mapped[str] = mapped_column(String(200), default="")
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    title: Mapped[str] = mapped_column(String(240))
    plain_summary: Mapped[str] = mapped_column(Text, default="")
    ecosystem_type: Mapped[str] = mapped_column(String(80), default="freshwater_stream")
    collection_summary: Mapped[str] = mapped_column(Text, default="")

    # Consent tier: "closed" | "request" | "derived_only" | "open_with_attribution"
    default_consent_tier: Mapped[str] = mapped_column(String(40), default="request")
    # Optional steward override for external coordinate precision
    external_precision_override: Mapped[str | None] = mapped_column(String(40), nullable=True)

    sovereignty_label: Mapped[str] = mapped_column(String(240))
    tk_bc_labels: Mapped[list] = mapped_column(JSON, default=list)
    indigenous_metadata_bundle: Mapped[dict] = mapped_column(JSON, default=dict)

    faire_project_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    faire_field_names: Mapped[list] = mapped_column(JSON, default=list)
    faire_validation_report: Mapped[dict] = mapped_column(JSON, default=dict)

    # D4I two storage zones: "raw_only" | "raw_and_harmonized"
    zone_state: Mapped[str] = mapped_column(String(40), default="raw_only")
    raw_storage_key: Mapped[str] = mapped_column(String(300), default="")
    harmonized_storage_key: Mapped[str] = mapped_column(String(300), default="")

    status: Mapped[str] = mapped_column(String(40), default="active")
    last_governance_note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Sample(Base):
    __tablename__ = "samples"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(String(64), ForeignKey("datasets.id"), index=True)
    samp_name: Mapped[str] = mapped_column(String(120), index=True)
    event_date: Mapped[str] = mapped_column(String(40))
    decimal_latitude: Mapped[float] = mapped_column(Float)
    decimal_longitude: Mapped[float] = mapped_column(Float)
    coordinate_uncertainty_in_meters: Mapped[float] = mapped_column(Float, default=5.0)
    geo_loc_name: Mapped[str] = mapped_column(String(200))
    habitat: Mapped[str] = mapped_column(String(120))
    env_broad_scale: Mapped[str] = mapped_column(String(160))
    env_local_scale: Mapped[str] = mapped_column(String(160))
    env_medium: Mapped[str] = mapped_column(String(160))
    samp_collect_device: Mapped[str] = mapped_column(String(160))
    water_volume_filtered_ml: Mapped[float] = mapped_column(Float, default=1000.0)
    target_gene: Mapped[str] = mapped_column(String(80))
    sequencing_lab: Mapped[str] = mapped_column(String(200))

    information_withheld: Mapped[str] = mapped_column(Text, default="")
    data_generalization: Mapped[str] = mapped_column(Text, default="")

    # Per-sample sovereignty & spatial overrides
    consent_tier_override: Mapped[str | None] = mapped_column(String(40), nullable=True)
    location_precision_override: Mapped[str | None] = mapped_column(String(40), nullable=True)
    culturally_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)
    cultural_sensitivity_note: Mapped[str] = mapped_column(Text, default="")
    extra_faire_fields: Mapped[dict] = mapped_column(JSON, default=dict)


class Detection(Base):
    __tablename__ = "detections"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    sample_id: Mapped[str] = mapped_column(String(64), ForeignKey("samples.id"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(64), ForeignKey("datasets.id"), index=True)
    asv_id: Mapped[str] = mapped_column(String(80))
    scientific_name: Mapped[str] = mapped_column(String(200), index=True)
    vernacular_name: Mapped[str] = mapped_column(String(200), default="")
    taxon_rank: Mapped[str] = mapped_column(String(60), default="species")
    kingdom: Mapped[str] = mapped_column(String(80), default="Animalia")
    phylum: Mapped[str] = mapped_column(String(80), default="Chordata")
    class_name: Mapped[str] = mapped_column(String(80), default="")
    order_name: Mapped[str] = mapped_column(String(80), default="")
    family: Mapped[str] = mapped_column(String(80), default="")
    genus: Mapped[str] = mapped_column(String(80), default="")
    read_count: Mapped[int] = mapped_column(Integer)
    confidence: Mapped[float] = mapped_column(Float)
    assay_name: Mapped[str] = mapped_column(String(120))
    target_gene: Mapped[str] = mapped_column(String(60))
    dna_sequence: Mapped[str] = mapped_column(Text)
    pcr_primer_forward: Mapped[str] = mapped_column(String(120), default="")
    pcr_primer_reverse: Mapped[str] = mapped_column(String(120), default="")
    culturally_significant_species: Mapped[bool] = mapped_column(Boolean, default=False)
    human_dna_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    population_genetics_sensitive: Mapped[bool] = mapped_column(Boolean, default=False)


class ResearchRequest(Base):
    __tablename__ = "research_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    requester_user_id: Mapped[str] = mapped_column(String(80), index=True)
    requester_name: Mapped[str] = mapped_column(String(200))
    requester_organization: Mapped[str] = mapped_column(String(200))
    research_group_name: Mapped[str] = mapped_column(String(120))
    project_title: Mapped[str] = mapped_column(String(240))
    dataset_ids: Mapped[list] = mapped_column(JSON, default=list)

    # Gate progression (D4I Fig. 3):
    # "gate1_pending" -> "gate1_approved_awaiting_detailed" | "gate1_denied"
    # -> "gate2_dauc_review" -> "gate2_tribal_review" | "gate2_changes_requested" | "gate2_denied"
    # -> "workspace_active" -> "revoked" | "expired"
    status: Mapped[str] = mapped_column(String(60), default="gate1_pending", index=True)
    current_gate: Mapped[str] = mapped_column(String(40), default="GATE_1")

    # Gate 1: short paragraph (purpose, key objectives, general approach)
    initial_summary_paragraph: Mapped[str] = mapped_column(Text)

    # Gate 2: detailed research request
    detailed_objectives_and_methods: Mapped[str] = mapped_column(Text, default="")
    requested_scope: Mapped[str] = mapped_column(Text, default="")
    requested_team_user_ids: Mapped[list] = mapped_column(JSON, default=list)
    approved_team_user_ids: Mapped[list] = mapped_column(JSON, default=list)
    requested_duration_days: Mapped[int] = mapped_column(Integer, default=180)
    benefit_sharing_statement: Mapped[str] = mapped_column(Text, default="")
    reciprocity_and_reporting_plan: Mapped[str] = mapped_column(Text, default="")

    agreement_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("agreements.id"), nullable=True)
    standing_conditions: Mapped[str] = mapped_column(Text, default="")
    results_reports: Mapped[list] = mapped_column(JSON, default=list)
    revocation_reason: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SecuredWorkspace(Base):
    __tablename__ = "secured_workspaces"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    request_id: Mapped[str] = mapped_column(String(64), ForeignKey("research_requests.id"), unique=True)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    agreement_id: Mapped[str] = mapped_column(String(64), ForeignKey("agreements.id"))
    workspace_name: Mapped[str] = mapped_column(String(200))
    research_group_name: Mapped[str] = mapped_column(String(120))
    dataset_ids: Mapped[list] = mapped_column(JSON, default=list)
    approved_user_ids: Mapped[list] = mapped_column(JSON, default=list)
    download_disabled: Mapped[bool] = mapped_column(Boolean, default=True)
    preloaded_tools: Mapped[list] = mapped_column(
        JSON,
        default=lambda: [
            "Taxonomic Richness & Read Summary",
            "Habitat × Species Presence Matrix",
            "Marker Assay Confidence Breakdown",
            "Coarsened Spatial Effort Summary",
        ],
    )
    status: Mapped[str] = mapped_column(String(40), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ResearchProductRequest(Base):
    __tablename__ = "research_product_requests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    workspace_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("secured_workspaces.id"), nullable=True)
    dataset_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("datasets.id"), nullable=True)
    requested_by_user_id: Mapped[str] = mapped_column(String(80))
    requested_by_name: Mapped[str] = mapped_column(String(200))
    initiated_by_community: Mapped[bool] = mapped_column(Boolean, default=False)

    # "workspace_summary_table" | "workspace_figure" | "obis_dwca_release" | "gbif_dwca_release" | "obis_and_gbif_dwca_release"
    product_type: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(240))
    product_overview: Mapped[str] = mapped_column(Text)
    # Preview of summary numbers or DwC-A candidate stats so committees & Tribe see exact output
    product_payload_preview: Mapped[dict] = mapped_column(JSON, default=dict)

    # "pending_dauc" -> "pending_tribal_decision" -> "approved" | "denied" | "revoked"
    status: Mapped[str] = mapped_column(String(50), default="pending_dauc", index=True)
    # Benefit-sharing & DSI commercialization disclosure (Fox, NEJM 2020)
    commercialization_disclosure: Mapped[str] = mapped_column(String(60), default="")
    benefit_sharing_tier: Mapped[str] = mapped_column(String(60), default="non_monetary_capacity")
    dsi_sequence_derived: Mapped[bool] = mapped_column(Boolean, default=False)
    release_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class GateReviewRecord(Base):
    __tablename__ = "gate_review_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    request_id: Mapped[str | None] = mapped_column(String(64), ForeignKey("research_requests.id"), nullable=True, index=True)
    product_request_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_product_requests.id"), nullable=True, index=True
    )
    gate: Mapped[str] = mapped_column(String(20))  # "GATE_1" | "GATE_2" | "GATE_3"
    governance_body_code: Mapped[str] = mapped_column(String(80))
    reviewer_user_id: Mapped[str] = mapped_column(String(80))
    reviewer_name: Mapped[str] = mapped_column(String(200))
    # "approved" | "recommended_approval" | "changes_requested" | "denied" | "advisory_note"
    decision: Mapped[str] = mapped_column(String(40))
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PublishedRelease(Base):
    __tablename__ = "published_releases"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(64), ForeignKey("datasets.id"), index=True)
    product_request_id: Mapped[str] = mapped_column(String(64), ForeignKey("research_product_requests.id"))
    target_portal: Mapped[str] = mapped_column(String(40))  # "OBIS" | "GBIF" | "OBIS_AND_GBIF"
    applied_tier: Mapped[str] = mapped_column(String(40))
    applied_precision: Mapped[str] = mapped_column(String(40))
    exported_record_count: Mapped[int] = mapped_column(Integer)
    excluded_sensitive_count: Mapped[int] = mapped_column(Integer, default=0)
    exported_occurrence_ids: Mapped[list] = mapped_column(JSON, default=list)
    storage_key: Mapped[str] = mapped_column(String(300))
    payload_sha256: Mapped[str] = mapped_column(String(80))
    network_publish_status: Mapped[str] = mapped_column(String(80), default="stubbed_archive_ready")
    external_tracking_ids: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(40), default="published")  # "published" | "revoked"
    ledger_entry_hash: Mapped[str] = mapped_column(String(80))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TakedownManifest(Base):
    __tablename__ = "takedown_manifests"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    release_id: Mapped[str] = mapped_column(String(64), ForeignKey("published_releases.id"), index=True)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(64), ForeignKey("datasets.id"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    manifest_json: Mapped[dict] = mapped_column(JSON)
    manifest_sha256: Mapped[str] = mapped_column(String(80))
    ledger_entry_hash: Mapped[str] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BackupRecord(Base):
    __tablename__ = "backup_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    remote_sftp_path: Mapped[str] = mapped_column(String(300))
    bundle_sha256: Mapped[str] = mapped_column(String(80))
    encrypted_bytes: Mapped[int] = mapped_column(Integer)
    included_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    transport_method: Mapped[str] = mapped_column(String(80), default="sftp_ed25519_aes256gcm")
    status: Mapped[str] = mapped_column(String(40), default="completed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"

    sequence_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp_utc: Mapped[str] = mapped_column(String(50))
    community_id: Mapped[str] = mapped_column(String(64), index=True)
    actor_id: Mapped[str] = mapped_column(String(120))
    actor_name: Mapped[str] = mapped_column(String(200))
    actor_role: Mapped[str] = mapped_column(String(120))
    action_type: Mapped[str] = mapped_column(String(80), index=True)
    target_objects: Mapped[dict] = mapped_column(JSON, default=dict)
    policy_version_id: Mapped[str] = mapped_column(String(80))
    rationale: Mapped[str] = mapped_column(Text, default="")
    previous_hash: Mapped[str] = mapped_column(String(80))
    entry_hash: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    signature: Mapped[str] = mapped_column(String(200))
    public_key_pem: Mapped[str] = mapped_column(Text)


class CulturalCertification(Base):
    __tablename__ = "cultural_certifications"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    # "researcher" | "data_generator" | "institution" | "project"
    subject_type: Mapped[str] = mapped_column(String(40), default="researcher")
    subject_id: Mapped[str] = mapped_column(String(120), index=True)
    subject_name: Mapped[str] = mapped_column(String(200))
    organization: Mapped[str] = mapped_column(String(200), default="")
    issuing_body: Mapped[str] = mapped_column(String(200), default="Pan-Tribal eDNA Oversight Rōpū")
    competencies_verified: Mapped[list] = mapped_column(JSON, default=list)
    # "active" | "suspended" | "decertified" | "expired"
    status: Mapped[str] = mapped_column(String(40), default="active", index=True)
    revocation_reason: Mapped[str] = mapped_column(Text, default="")
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReconsentEvent(Base):
    __tablename__ = "reconsent_events"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    workspace_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("secured_workspaces.id"), nullable=True, index=True
    )
    request_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_requests.id"), nullable=True, index=True
    )
    dataset_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("datasets.id"), nullable=True, index=True
    )
    # "new_research_question" | "steward_turnover" | "researcher_turnover" | "agreement_renewal"
    trigger_type: Mapped[str] = mapped_column(String(60))
    # "pending_reconsent" | "approved" | "denied"
    status: Mapped[str] = mapped_column(String(40), default="pending_reconsent", index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    triggered_by_user_id: Mapped[str] = mapped_column(String(80))
    triggered_by_name: Mapped[str] = mapped_column(String(200))
    decided_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    decision_notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TerritoryCoConsent(Base):
    __tablename__ = "territory_coconsents"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    dataset_id: Mapped[str] = mapped_column(String(64), ForeignKey("datasets.id"), index=True)
    territory_name: Mapped[str] = mapped_column(String(200))
    authority_name: Mapped[str] = mapped_column(String(200))
    # "pending" | "approved" | "denied"
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    is_interim_delegation: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    decided_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReferenceLibrary(Base):
    __tablename__ = "reference_libraries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    name: Mapped[str] = mapped_column(String(240))
    description: Mapped[str] = mapped_column(Text, default="")
    consent_tier: Mapped[str] = mapped_column(String(40), default="request")
    # "active" | "revoked"
    status: Mapped[str] = mapped_column(String(40), default="active", index=True)
    approved_workspace_ids: Mapped[list] = mapped_column(JSON, default=list)
    tk_bc_labels: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReferenceSequence(Base):
    __tablename__ = "reference_sequences"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    library_id: Mapped[str] = mapped_column(String(64), ForeignKey("reference_libraries.id"), index=True)
    accession_code: Mapped[str] = mapped_column(String(100), index=True)
    scientific_name: Mapped[str] = mapped_column(String(200))
    vernacular_name: Mapped[str] = mapped_column(String(200), default="")
    target_gene: Mapped[str] = mapped_column(String(80))
    dna_sequence: Mapped[str] = mapped_column(Text)
    taonga_species: Mapped[bool] = mapped_column(Boolean, default=False)
    provenance_territory: Mapped[str] = mapped_column(String(200), default="")


class BenefitSharingObligation(Base):
    __tablename__ = "benefit_sharing_obligations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True, default=new_id)
    community_id: Mapped[str] = mapped_column(String(64), ForeignKey("communities.id"), index=True)
    request_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_requests.id"), nullable=True, index=True
    )
    agreement_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("agreements.id"), nullable=True, index=True
    )
    product_request_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("research_product_requests.id"), nullable=True, index=True
    )
    dataset_id: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("datasets.id"), nullable=True, index=True
    )
    # "non_monetary_capacity" | "milestone_and_royalty"
    obligation_tier: Mapped[str] = mapped_column(String(60), default="non_monetary_capacity")
    commercial_use_declared: Mapped[bool] = mapped_column(Boolean, default=False)
    dsi_derived: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str] = mapped_column(Text)
    monetary_terms_summary: Mapped[str] = mapped_column(Text, default="")
    # "pledged" | "in_progress" | "fulfilled" | "waived" | "breached"
    fulfillment_status: Mapped[str] = mapped_column(String(40), default="pledged", index=True)
    fulfillment_evidence: Mapped[str] = mapped_column(Text, default="")
    created_by_user_id: Mapped[str] = mapped_column(String(80), default="")
    created_by_name: Mapped[str] = mapped_column(String(200), default="")
    verified_by_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
