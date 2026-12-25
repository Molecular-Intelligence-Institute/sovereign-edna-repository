# Declarative Policy Schema & Default Consent Tiers

> **Co-Design Principle:** All policy rules, participation mode constraints, and consent tiers in this repository are stored as **versioned JSON data in PostgreSQL (`community_policies`)**, never hard-coded in application logic. A Community Data Steward can update tier rules, coordinate precision, or export permissions at runtime without redeploying code. Every policy edit creates a new immutable `policy_version` and records a signed entry in the community ledger.

---

## 1. Two-Layer Governance Evaluation Model

To reconcile the **D4I TDR participation model** (Anderson, Tsosie et al., *Nature Genetics* 2025, Fig. 2 & Fig. 3) with **eDNA consent tiers** and **per-sample overrides**, the Policy Engine evaluates every operation in strict order (**deny by default**):

1. **Community Participation Mode Gate (from Active `data_upload_and_storage` Agreement)**
   - `storage_only`: **Hard stop for all external/research operations.** Only authenticated `data_steward`, `tribal_decision_maker`, and community `viewer` members of the governing community may view metadata or samples. Dataset is excluded from the public catalogue, researcher portal, harmonization workspace, federated index, and OBIS/GBIF publishing.
   - `research_with_conditions`: Permits listing in the public/researcher catalogue (unless dataset tier is `closed`) and evaluation under the dataset/sample consent tier + active Gate 2/Gate 3 approvals.
   - `available_broadly`: Permits streamlined researcher workspace access under the community's standing agreement terms (unless dataset/sample tier is `closed`), while **still prohibiting raw downloads** and **still requiring community initiation + Gate 3 approval** for any external product or OBIS/GBIF release.
2. **Effective Consent Tier Resolution**
   - For a dataset-level check: `effective_tier = dataset.default_consent_tier`.
   - For a sample- or detection-level check: `effective_tier = sample.consent_tier_override ?? dataset.default_consent_tier`.
   - If `sample.culturally_sensitive == true`, the engine enforces `max_external_precision = policy.culturally_sensitive_override.location_precision` (default: `withheld`) and strips raw ASV sequences on external views unless explicitly overridden by Tribal decision.
3. **Agreement & Gate Verification**
   - Researcher workspace reads require:
     - An active, non-expired, non-revoked `data_transfer_ownership_and_use` Agreement;
     - Gate 2 final approval by the governing Tribal Nation (`status == "WORKSPACE_ACTIVE"`);
     - **Per-person authorization**: `actor.user_id` must explicitly appear in `agreement.approved_user_ids` (enforcing D4I Fig. 2's *"One person was approved access"* rule).
   - Research product downloads and OBIS/GBIF Darwin Core Archive pushes require:
     - Gate 3 approval (`product_status == "APPROVED"`) by both the Data Access and Use Committee and the governing Tribal Nation;
     - For OBIS/GBIF publishing: `initiated_by_community == true` **and** `tier_rule.allow_obis_gbif_publish == true`.

---

## 2. JSON Schema (`CommunityPolicyDocument`)

Every row in `community_policies` stores an immutable `version` integer, `community_id`, `created_by`, `created_at`, `rationale`, and a validated `policy_json` conforming to the following JSON Schema:

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://ntvedna.example.org/schemas/community-policy-v1.json",
  "title": "CommunityPolicyDocument",
  "type": "object",
  "required": [
    "schema_version",
    "default_deny",
    "participation_modes",
    "tiers",
    "culturally_sensitive_rules",
    "publishing_rules"
  ],
  "properties": {
    "schema_version": { "type": "string", "const": "1.0" },
    "default_deny": { "type": "boolean", "const": true },
    "participation_modes": {
      "type": "object",
      "additionalProperties": {
        "type": "object",
        "required": [
          "label",
          "allow_public_catalogue",
          "allow_research_requests",
          "allow_harmonization_if_opted_in",
          "allow_external_publishing"
        ],
        "properties": {
          "label": { "type": "string" },
          "description": { "type": "string" },
          "allow_public_catalogue": { "type": "boolean" },
          "allow_research_requests": { "type": "boolean" },
          "allow_harmonization_if_opted_in": { "type": "boolean" },
          "allow_external_publishing": { "type": "boolean" }
        }
      }
    },
    "tiers": {
      "type": "object",
      "additionalProperties": {
        "type": "object",
        "required": [
          "label",
          "plain_language_summary",
          "discoverable_in_catalogue",
          "accepts_data_use_requests",
          "workspace_access_allowed",
          "workspace_view_form",
          "raw_download_allowed",
          "allow_gate3_product_export",
          "allow_obis_gbif_publish",
          "export_transform",
          "location_precision_workspace",
          "location_precision_external",
          "require_attribution_and_labels"
        ],
        "properties": {
          "label": { "type": "string" },
          "plain_language_summary": { "type": "string" },
          "discoverable_in_catalogue": { "type": "boolean" },
          "accepts_data_use_requests": { "type": "boolean" },
          "workspace_access_allowed": { "type": "boolean" },
          "workspace_view_form": {
            "type": "string",
            "enum": ["none", "aggregated_summary_only", "sample_and_detection_tables"]
          },
          "raw_download_allowed": {
            "type": "boolean",
            "const": false,
            "description": "D4I invariant: researchers never download raw data."
          },
          "allow_gate3_product_export": { "type": "boolean" },
          "allow_obis_gbif_publish": { "type": "boolean" },
          "export_transform": {
            "type": "object",
            "required": [
              "mode",
              "strip_sample_ids",
              "aggregate_to_taxon_occurrence",
              "include_dna_sequence",
              "coarsen_dates_to_month"
            ],
            "properties": {
              "mode": {
                "type": "string",
                "enum": ["blocked", "summary_statistics_only", "aggregated_taxon_occurrence", "dwc_occurrence_with_dna_extension"]
              },
              "strip_sample_ids": { "type": "boolean" },
              "aggregate_to_taxon_occurrence": { "type": "boolean" },
              "include_dna_sequence": { "type": "boolean" },
              "coarsen_dates_to_month": { "type": "boolean" }
            }
          },
          "location_precision_workspace": {
            "type": "string",
            "enum": ["exact", "1km_grid", "10km_grid", "watershed_centroid", "withheld"]
          },
          "location_precision_external": {
            "type": "string",
            "enum": ["exact", "1km_grid", "10km_grid", "watershed_centroid", "withheld"]
          },
          "require_attribution_and_labels": { "type": "boolean" }
        }
      }
    },
    "culturally_sensitive_rules": {
      "type": "object",
      "required": [
        "exclude_from_obis_gbif",
        "workspace_location_precision",
        "external_location_precision",
        "redact_asv_sequence_externally",
        "information_withheld_statement"
      ],
      "properties": {
        "exclude_from_obis_gbif": { "type": "boolean" },
        "workspace_location_precision": {
          "type": "string",
          "enum": ["10km_grid", "watershed_centroid", "withheld"]
        },
        "external_location_precision": {
          "type": "string",
          "enum": ["watershed_centroid", "withheld"]
        },
        "redact_asv_sequence_externally": { "type": "boolean" },
        "information_withheld_statement": { "type": "string" }
      }
    },
    "publishing_rules": {
      "type": "object",
      "required": [
        "require_community_initiation",
        "require_gate3_approval",
        "embed_local_contexts_in_eml_and_dynamic_properties",
        "require_indigenous_metadata_bundle"
      ],
      "properties": {
        "require_community_initiation": { "type": "boolean", "const": true },
        "require_gate3_approval": { "type": "boolean", "const": true },
        "embed_local_contexts_in_eml_and_dynamic_properties": { "type": "boolean" },
        "require_indigenous_metadata_bundle": { "type": "boolean" }
      }
    }
  }
}
```

---

## 3. The Four Default Consent Tiers (Plain-Language & Technical Matrix)

Communities can edit any parameter below or define custom tiers in `community_policies`. The repository ships with these four defaults:

| Rule / Parameter | 1. `closed` ("Closed — Community Only") | 2. `request` ("Request — Reviewed Research Access") | 3. `derived_only` ("Derived Only — Coarsened Summaries") | 4. `open_with_attribution` ("Open with Attribution — Publishable by Community") |
| :--- | :--- | :--- | :--- | :--- |
| **Plain-language meaning for Data Stewards** | Only our community's authorized members can see this dataset. Outside researchers cannot see or request it. | Listed in the catalogue by summary only. Researchers must pass all 3 review gates and sign our agreement to analyze it inside a locked workspace. | Only aggregated, coarsened species summaries may be analyzed or released after Gate 3 review; individual sample details stay private. | Eligible for community-initiated publishing to OBIS/GBIF (after Gate 3 product approval) with coarsened coordinates, full community attribution, and TK/BC Labels. Raw downloads remain disabled. |
| **Listed in Public/Researcher Catalogue?** | `false` | `true` (FAIRe field summary + counts only) | `true` (FAIRe field summary + counts only) | `true` (FAIRe field summary + counts only) |
| **Accepts Gate 1/2 Data-Use Requests?** | `false` | `true` | `true` | `true` |
| **Secured Workspace View (for approved persons)** | `none` | `sample_and_detection_tables` (download disabled) | `aggregated_summary_only` (download disabled) | `sample_and_detection_tables` (download disabled) |
| **Raw File Download Allowed?** | `false` | `false` | `false` | `false` |
| **Workspace Coordinate Precision** | `withheld` | `1km_grid` | `10km_grid` | `1km_grid` |
| **External / Published Coordinate Precision** | `withheld` | `10km_grid` (Gate 3 summary charts/tables only) | `10km_grid` | `10km_grid` (configurable to `1km_grid` or `exact` by Steward) |
| **OBIS / GBIF Publishable (Community-Initiated + Gate 3)?** | `false` | `false` | `true` (strictly aggregated taxon-occurrence; sample IDs & raw ASV sequences stripped) | `true` (Darwin Core Occurrence + `DNADerivedData` with community attribution & TK/BC Labels) |
| **Export Transform (`strip_sample_ids`)** | N/A (Blocked) | `true` | `true` | `false` (uses anonymized/scoped event hashes if requested) |
| **Export Transform (`aggregate_to_taxon_occurrence`)** | N/A (Blocked) | `true` | `true` | `false` (1 row per sample-taxon detection, excluding culturally sensitive samples) |
| **Export Transform (`include_dna_sequence`)** | `false` | `false` | `false` | `true` (ASV sequence included in `DNADerivedData`, except culturally sensitive overrides) |

---

## 4. Coordinate Coarsening & Darwin Core Field Mapping

When the Policy Engine transforms spatial coordinates for a researcher workspace, public comparison map, or Gate 3 OBIS/GBIF export, it applies deterministic rounding and populates Darwin Core uncertainty and withholding terms:

| Precision Level | Coordinate Transform | `coordinateUncertaintyInMeters` | Darwin Core `dataGeneralizations` | Darwin Core `informationWithheld` |
| :--- | :--- | :--- | :--- | :--- |
| `exact` (Community internal view only by default) | Unmodified `decimalLatitude`, `decimalLongitude` | Field-measured value (e.g., `5` m) | *Empty* | *Empty* |
| `1km_grid` | Rounded to `0.01°` (~1.1 km) | `1100` | `"Coordinates generalized to 0.01 degree (~1 km) grid per governing Tribal Nation data policy."` | `"Exact sampling site coordinates withheld under Tribal data sovereignty policy."` |
| `10km_grid` | Rounded to `0.1°` (~11 km) | `11000` | `"Coordinates generalized to 0.1 degree (~10 km) grid per governing Tribal Nation data policy."` | `"Exact sampling site coordinates and micro-habitat identifiers withheld under Tribal data sovereignty policy."` |
| `watershed_centroid` | Replaced with community-defined HUC/watershed centroid | `25000` | `"Coordinates generalized to watershed centroid per governing Tribal Nation data policy."` | `"Site-specific coordinates withheld to protect culturally significant waters."` |
| `withheld` | `decimalLatitude = null`, `decimalLongitude = null` | `null` | `"Spatial coordinates withheld."` | `"Location withheld by governing Tribal Nation to protect culturally sensitive site or species (CARE Principles / TK Culturally Sensitive Label)."` |

---

## 5. Indigenous Metadata Bundle & Local Contexts Serialization on Export

FAIRe natively supplies only `informationWithheld` and `dataGeneralization`. To match the **Collaboratory for Indigenous Data Governance Indigenous Metadata Bundle (2023)** and **GBIF's Indigenous Data Governance Task Group pilots (2025)**, every allowed export embeds:

1. **Dataset-level `eml.xml`**:
   - `<intellectualRights>`: Explicit CARE/OCAP governance notice, Local Contexts Label titles and human-readable community texts, and prohibition on unauthorized commercial/extractive secondary use.
   - `<creator>`, `<metadataProvider>`, `<associatedParty role="rightsHolder">`: Governing Tribal Nation / community authority.
   - `<additionalMetadata><metadata><indigenousGovernance>`: Machine-readable block containing `governingAuthority`, `fpicAgreementId`, `policyVersion`, `localContextsProjectUrl`, and full array of applied `tkLabels`, `bcLabels`, and `notices` (each with `code`, `name`, `hubUri`, `svgIconUrl`, `communityText`).
2. **Record-level `occurrence.txt` (`dynamicProperties`)**:
   - Compact JSON object attached to every exported occurrence row so labels survive downstream aggregation even when rows are separated from `eml.xml`:
     ```json
     {
       "indigenousGovernance": {
         "governingCommunity": "Tidelands Salmon & Creek Stewardship Council (Fictional Demo Nation)",
         "sovereigntyFramework": ["CARE", "OCAP", "D4I-TDR"],
         "localContextsProjectId": "lc-proj-demo-fictional-001",
         "labels": ["BC_P", "BC_CV", "BC_RU", "TK_A"],
         "policyVersion": 1,
         "ledgerReleaseEntryHash": "9f84c2..."
       }
     }
     ```

---

## 6. Adams et al. (2026) Sovereign Ecosystem Policy Extensions

To close the governance and eDNA-privacy gaps identified in Adams, Roberts & Wilcox (2026) — see [GAP_ANALYSIS_ADAMS_2026.md](GAP_ANALYSIS_ADAMS_2026.md) — `community_policies.policy_json` supports four additional declarative rule blocks. Consistent with the repository's pure-data design, all four blocks are stored as versioned JSON in PostgreSQL and evaluated at runtime without code redeployment.

### 6.1 Extended JSON Schema Blocks

```json
{
  "certification_rules": {
    "type": "object",
    "required": [
      "require_researcher_certification",
      "required_competency_count",
      "allow_pan_tribal_decertification"
    ],
    "properties": {
      "require_researcher_certification": { "type": "boolean" },
      "required_competency_count": { "type": "integer", "minimum": 0, "maximum": 6 },
      "allow_pan_tribal_decertification": { "type": "boolean" }
    }
  },
  "reconsent_rules": {
    "type": "object",
    "required": [
      "require_reconsent_on_new_question",
      "require_reconfirmation_on_personnel_turnover",
      "block_workspace_while_pending"
    ],
    "properties": {
      "require_reconsent_on_new_question": { "type": "boolean" },
      "require_reconfirmation_on_personnel_turnover": { "type": "boolean" },
      "block_workspace_while_pending": { "type": "boolean" }
    }
  },
  "federated_governance_rules": {
    "type": "object",
    "required": [
      "require_all_territory_coconsents",
      "allow_interim_placeholder_governance",
      "pan_tribal_oversight_body_code"
    ],
    "properties": {
      "require_all_territory_coconsents": { "type": "boolean" },
      "allow_interim_placeholder_governance": { "type": "boolean" },
      "pan_tribal_oversight_body_code": { "type": "string" }
    }
  },
  "privacy_guard_rules": {
    "type": "object",
    "required": [
      "block_human_dna_export",
      "redact_population_level_haplotypes",
      "human_dna_withheld_statement",
      "haplotype_withheld_statement"
    ],
    "properties": {
      "block_human_dna_export": { "type": "boolean" },
      "redact_population_level_haplotypes": { "type": "boolean" },
      "human_dna_withheld_statement": { "type": "string" },
      "haplotype_withheld_statement": { "type": "string" }
    }
  }
}
```

### 6.2 Default Configuration Example

```json
{
  "certification_rules": {
    "require_researcher_certification": true,
    "required_competency_count": 6,
    "allow_pan_tribal_decertification": true
  },
  "reconsent_rules": {
    "require_reconsent_on_new_question": true,
    "require_reconfirmation_on_personnel_turnover": true,
    "block_workspace_while_pending": true
  },
  "federated_governance_rules": {
    "require_all_territory_coconsents": true,
    "allow_interim_placeholder_governance": true,
    "pan_tribal_oversight_body_code": "pan_tribal_ropu"
  },
  "privacy_guard_rules": {
    "block_human_dna_export": true,
    "redact_population_level_haplotypes": true,
    "human_dna_withheld_statement": "Human-origin DNA reads quarantined and withheld under community data sovereignty policy.",
    "haplotype_withheld_statement": "Intra-specific population-level haplotype sequences redacted to prevent unauthorized local genetic variation disclosure."
  }
}
```

### 6.3 Field Reference & Enforcement Points

| Policy Block | Field | Type | Purpose & Runtime Enforcement |
| :--- | :--- | :--- | :--- |
| `certification_rules` | `require_researcher_certification` | `boolean` | When `true`, external researchers must hold an active, non-revoked cultural competency certification before Gate 2 approval or secured workspace reads succeed. |
| `certification_rules` | `required_competency_count` | `integer` | Minimum number of Box 1 competency domains (0–6) a researcher, project, or institution must satisfy for valid certification. |
| `certification_rules` | `allow_pan_tribal_decertification` | `boolean` | When `true`, both the local governing *hapori* and the designated pan-tribal *rōpū* oversight body can de-certify an actor and immediately suspend workspace/reference access. |
| `reconsent_rules` | `require_reconsent_on_new_question` | `boolean` | Requires explicit *hapori* re-consent whenever an approved project proposes a secondary research question or new data-mining purpose. |
| `reconsent_rules` | `require_reconfirmation_on_personnel_turnover` | `boolean` | Requires relationship/permission re-confirmation when mandated community stewards or approved project personnel change. |
| `reconsent_rules` | `block_workspace_while_pending` | `boolean` | When `true`, active secured workspace queries are denied (`403`) until all pending re-consent or personnel-turnover re-confirmations are approved. |
| `federated_governance_rules` | `require_all_territory_coconsents` | `boolean` | When `true`, multi-*rohe* or overlapping-territory datasets require explicit co-consent from **every** governing territory before research workspace access or export is permitted. |
| `federated_governance_rules` | `allow_interim_placeholder_governance` | `boolean` | Permits an overarching pan-tribal body to act as interim placeholder steward when a local *hapori* lacks *kaitiaki* capacity, pending handback to *mana whenua*. |
| `federated_governance_rules` | `pan_tribal_oversight_body_code` | `string` | Governance body code (e.g., `pan_tribal_ropu`) authorized to exercise tier-2 oversight, interim stewardship, and pan-tribal de-certification. |
| `privacy_guard_rules` | `block_human_dna_export` | `boolean` | Quarantines incidental human-origin eDNA reads (*Homo sapiens* / *tāngata Māori* privacy guard) and excludes them from workspace views and Gate 3 / DwC-A exports. |
| `privacy_guard_rules` | `redact_population_level_haplotypes` | `boolean` | Suppresses intra-specific haplotype sequence resolution in workspace summaries and external exports to prevent unconsented population-genetics inference. |
| `privacy_guard_rules` | `human_dna_withheld_statement` | `string` | Standard provenance notice populated into `informationWithheld` / audit metadata when human DNA reads are quarantined. |
| `privacy_guard_rules` | `haplotype_withheld_statement` | `string` | Standard provenance notice populated into `informationWithheld` / audit metadata when population-level haplotype data are redacted. |

---

## 7. Benefit-Sharing & Commercialization Clauses (`benefit_sharing_rules`)

To address Digital Sequence Information (DSI) and anti-extractive benefit-sharing obligations (Fox, *NEJM* 2020), `community_policies.policy_json` includes an optional declarative `benefit_sharing_rules` block:

```json
{
  "benefit_sharing_rules": {
    "commercial_use_allowed": false,
    "bioprospecting_prohibited": true,
    "dsi_obligations_enabled": true,
    "required_tier": "non_monetary_capacity",
    "require_disclosure_on_gate3": true,
    "require_benefit_sharing_plan_on_gate2": true,
    "non_commercial_withheld_statement": "Commercial bioprospecting, patenting, or monetization of Digital Sequence Information (DSI) is prohibited under governing community benefit-sharing policy (TK Non-Commercial / CARE Principles)."
  }
}
```

| Field | Type | Purpose & Runtime Enforcement |
| :--- | :--- | :--- |
| `commercial_use_allowed` | `boolean` | Default `false`. When `false`, Gate 2 and Gate 3 requests declaring commercial intent are denied (`403`) and logged as `BENEFIT_SHARING_POLICY_DENIED`. |
| `bioprospecting_prohibited` | `boolean` | When `true`, blocks commercial requests flagged as `dsi_sequence_derived=true`. |
| `dsi_obligations_enabled` | `boolean` | Tracks Digital Sequence Information (DSI) provenance on executed agreements, Gate 3 requests, and `benefit_sharing_obligations` records. |
| `required_tier` | `string` | One of `"none"`, `"non_monetary_capacity"`, or `"milestone_and_royalty"`. When `"milestone_and_royalty"`, commercial requests must declare matching tier terms. |
| `require_disclosure_on_gate3` | `boolean` | When `true`, researcher-initiated Gate 3 product requests must supply `commercialization_disclosure` (`"non_commercial_only"` or `"commercial_intent_disclosed"`). |
| `require_benefit_sharing_plan_on_gate2` | `boolean` | Flags Gate 2 benefit-sharing clause inclusion inside executed `data_transfer_ownership_and_use` agreements. |
| `non_commercial_withheld_statement` | `string` | Rationale returned and recorded in the signed ledger when commercial/bioprospecting use is denied. |

Fulfillment of pledged obligations (`pledged` -> `in_progress` -> `fulfilled` / `waived` / `breached`) is tracked via `/api/ecosystem/benefit-sharing` and recorded in the Ed25519-signed hash-chained ledger (`BENEFIT_SHARING_OBLIGATION_RECORDED`, `BENEFIT_SHARING_STATUS_UPDATED`).


