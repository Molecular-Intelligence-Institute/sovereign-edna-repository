from pydantic import BaseModel, Field
from typing import Any


class ActorContext(BaseModel):
    user_id: str
    username: str
    display_name: str
    email: str = ""
    organization: str = ""
    research_group: str | None = None
    community_id: str | None = None
    roles: list[str] = Field(default_factory=list)
    auth_source: str = "keycloak_oidc"


class DatasetGovernanceUpdate(BaseModel):
    consent_tier: str
    external_precision_override: str | None = None
    sovereignty_label: str | None = None
    tk_bc_labels: list[dict[str, Any]] | None = None
    reason: str = Field(..., min_length=3)


class SampleOverrideUpdate(BaseModel):
    consent_tier_override: str | None = None
    location_precision_override: str | None = None
    culturally_sensitive: bool | None = None
    cultural_sensitivity_note: str | None = None
    reason: str = Field(..., min_length=3)


class CommunityModeUpdate(BaseModel):
    participation_mode: str
    harmonization_opt_in: bool
    federated_listing_enabled: bool
    reason: str = Field(..., min_length=3)


class PolicyUpdatePayload(BaseModel):
    policy_json: dict[str, Any]
    rationale: str = Field(..., min_length=5)


class AgreementCreatePayload(BaseModel):
    agreement_type: str
    title: str
    counterparty_name: str
    research_group_name: str | None = None
    approved_user_ids: list[str] = Field(default_factory=list)
    dataset_ids: list[str] = Field(default_factory=list)
    terms_json: dict[str, Any] = Field(default_factory=dict)
    signed_by_community: str = ""
    signed_by_counterparty: str = ""


class Gate1InitialRequestCreate(BaseModel):
    community_id: str
    project_title: str = Field(..., min_length=5)
    research_group_name: str = Field(..., min_length=2)
    dataset_ids: list[str] = Field(..., min_length=1)
    initial_summary_paragraph: str = Field(..., min_length=20)


class Gate1DecisionPayload(BaseModel):
    decision: str  # "approved" | "denied"
    notes: str = Field(..., min_length=3)


class Gate2DetailedSubmitPayload(BaseModel):
    detailed_objectives_and_methods: str = Field(..., min_length=20)
    requested_scope: str = Field(..., min_length=10)
    requested_team_user_ids: list[str] = Field(..., min_length=1)
    requested_duration_days: int = Field(default=180, ge=1, le=1825)
    benefit_sharing_statement: str = Field(..., min_length=15)
    reciprocity_and_reporting_plan: str = Field(..., min_length=10)
    commercial_use_intended: bool = False
    dsi_sequence_derived: bool = False
    benefit_sharing_tier: str = "non_monetary_capacity"


class GateReviewPayload(BaseModel):
    governance_body_code: str
    # "approved" | "recommended_approval" | "changes_requested" | "denied" | "advisory_note"
    decision: str
    notes: str = Field(..., min_length=3)
    approved_team_user_ids: list[str] | None = None
    standing_conditions: str | None = None


class ResultsReportBackPayload(BaseModel):
    summary_title: str = Field(..., min_length=4)
    findings_plain_language: str = Field(..., min_length=15)
    community_benefit_outcomes: str = Field(..., min_length=10)


class Gate3ProductRequestCreate(BaseModel):
    community_id: str
    workspace_id: str | None = None
    dataset_id: str | None = None
    product_type: str
    title: str = Field(..., min_length=4)
    product_overview: str = Field(..., min_length=10)
    commercialization_disclosure: str | None = None
    commercial_use_intended: bool = False
    dsi_sequence_derived: bool = False
    benefit_sharing_tier: str | None = None


class RevocationPayload(BaseModel):
    reason: str = Field(..., min_length=5)
    new_consent_tier: str | None = "closed"


class CulturalCertificationCreate(BaseModel):
    community_id: str
    subject_type: str = "researcher"  # "researcher" | "data_generator" | "institution" | "project"
    subject_id: str = Field(..., min_length=2)
    subject_name: str = Field(..., min_length=2)
    organization: str = ""
    issuing_body: str = "Pan-Tribal eDNA Oversight Rōpū"
    competencies_verified: list[str] = Field(default_factory=list)
    status: str = "active"
    expires_in_days: int | None = 365


class DecertifyPayload(BaseModel):
    reason: str = Field(..., min_length=5)


class ReconsentEventCreate(BaseModel):
    community_id: str
    workspace_id: str | None = None
    request_id: str | None = None
    dataset_id: str | None = None
    trigger_type: str  # "new_research_question" | "steward_turnover" | "researcher_turnover" | "agreement_renewal"
    summary: str = Field(..., min_length=5)


class ReconsentDecisionPayload(BaseModel):
    decision: str  # "approved" | "denied"
    notes: str = Field(..., min_length=3)


class TerritoryCoConsentCreate(BaseModel):
    community_id: str
    dataset_id: str
    territory_name: str = Field(..., min_length=3)
    authority_name: str = Field(..., min_length=3)
    status: str = "pending"
    is_interim_delegation: bool = False
    notes: str = ""


class TerritoryCoConsentDecisionPayload(BaseModel):
    status: str  # "approved" | "denied"
    is_interim_delegation: bool = False
    notes: str = Field(..., min_length=3)


class InterimGovernanceUpdatePayload(BaseModel):
    interim_governance_active: bool
    interim_governance_body_code: str | None = "PAN_TRIBAL_ROPU"
    reason: str = Field(..., min_length=3)


class ReferenceLibraryRevokePayload(BaseModel):
    reason: str = Field(..., min_length=5)


class BenefitSharingObligationCreate(BaseModel):
    community_id: str
    request_id: str | None = None
    agreement_id: str | None = None
    product_request_id: str | None = None
    dataset_id: str | None = None
    obligation_tier: str = "non_monetary_capacity"
    commercial_use_declared: bool = False
    dsi_derived: bool = True
    description: str = Field(..., min_length=10)
    monetary_terms_summary: str = ""


class BenefitSharingStatusUpdatePayload(BaseModel):
    fulfillment_status: str  # "pledged" | "in_progress" | "fulfilled" | "waived" | "breached"
    fulfillment_evidence: str = Field(..., min_length=3)
