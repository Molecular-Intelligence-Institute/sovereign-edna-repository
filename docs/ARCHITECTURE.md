# Architecture — Sovereign eDNA Data Repository (Reference Proof of Concept)

> **Reference Implementation Notice (Non-Adoption Disclaimer)**
>
> As Anderson, Tsosie et al. (*Nature Genetics* 57, 2614–2619, 2025) emphasize, repositories built first by outsiders and offered to Tribal Nations afterwards are the exact extractive pattern the Data for Indigenous Implementations, Interventions, and Innovations Tribal Data Repository (D4I TDR) was created to reverse.
>
> **This codebase is an un-adopted reference proof of concept.** No Tribal Nation or Indigenous community has adopted or endorsed this implementation. Every governance default, committee structure, agreement template, and consent tier shipped here is a **placeholder meant to be co-designed, modified, or replaced by a governing community** under its own laws, protocols, and jurisdiction. The seed community (*Tidelands Salmon & Creek Stewardship Council — Fictional Demo Nation*) and its datasets are entirely fictional.

---

## 1. Design Philosophy & Authority Hierarchy

This proof of concept adapts the **D4I Tribal Data Repository** architecture (Native BioData Consortium / ASU / UW–Madison et al., *Nature Genetics* 2025) and a community-hosted containerized deployment model to **environmental DNA (eDNA)** metabarcoding and biodiversity data.

1. **Communities own the data; the platform enforces their decisions.** Deployment runs inside a community's own cloud account or on-premises hardware under Tribal jurisdiction.
2. **Deny by default.** Every read, workspace preload, analytical summary, and outbound export is evaluated against a declarative, database-stored community policy and active agreements. If no explicit rule and valid approval grant access, the operation is denied and recorded in the ledger.
3. **Researchers never download raw data.** Following D4I Fig. 2, approved researchers are granted **per-person access** to an isolated **Secured Analytic Workspace** preloaded with approved data and summary tools, with raw download disabled.
4. **All outbound outputs — including OBIS and GBIF publishing — cross Gate 3.** Leaving the workspace with a table, chart, or a Darwin Core Archive requires a **Research Product Request** reviewed by the Data Access and Use Committee and approved by the governing Tribal Nation. For OBIS/GBIF releases, **only the governing community can initiate the release**.
5. **Institutional memory & cryptographic accountability.** Every agreement, request, committee review, Tribal decision, researcher report-back, workspace access, outbound publish, and revocation is persisted in PostgreSQL and recorded in an **Ed25519-signed, SHA-256 hash-chained append-only ledger**.

---

## 2. System Topology & Component Diagram

```mermaid
flowchart LR
  subgraph TribalJurisdiction["Main Server — Community Deployment (Tribal Jurisdiction)"]
    KC["Keycloak OIDC\n(Front-End & API Auth\nLocal + Google OAuth)"]
    UI["Web Portal (React)\n• Public Lay Catalogue\n• Community Steward Dashboard\n• Governance Review Queues\n• Secured Researcher Workspace"]
    API["Policy-Enforced API (FastAPI)\n• Deny-by-Default Policy Engine\n• 3-Gate Workflow Engine\n• FAIRe Ingest & Validator\n• DwC-A / DNADerivedData Adapter\n• Signed Hash-Chained Ledger"]
    PG[("PostgreSQL\n• Communities & Policies (Data)\n• Stored Agreements (3 Types)\n• FAIRe Metadata & Detections\n• 3-Gate Institutional Memory\n• Append-Only Signed Ledger")]
    OBJ[("Object Storage (MinIO / S3)\nPer-Community Folder Isolation:\n• /communities/{id}/raw/\n• /communities/{id}/harmonized/\n• /communities/{id}/agreements/")]
    HARM["Harmonization Workspace\n(Opt-in per Community)"]
    WORK["Secured Project Workspaces\n(Group A / B / C — Per-Person\nAccess, Download Disabled)"]
  end

  subgraph PartnerBackup["Secondary Backup Server (Partner Institution)"]
    SFTP[("Encrypted SFTP Target\nSSH Key Auth Only\nRaw + Harmonized + Agreements")]
  end

  subgraph External["Optional External Consumers (Gate 3 Only)"]
    FED["Federated Access Point\n(Opt-in Catalogue Summaries Only)"]
    BIODIV["OBIS / GBIF Endpoints\n(Gate 3 Approved DwC-A +\nTK/BC Labels; Takedown Manifests)"]
  end

  KC --> UI
  KC --> API
  UI --> API
  API --> PG
  API --> OBJ
  OBJ --> HARM
  HARM --> OBJ
  OBJ --> WORK
  API -- "Encrypted Bundle over SFTP + SSH Key" --> SFTP
  API -- "Opt-in Public FAIRe Summary" --> FED
  API -- "Community-Initiated + Gate 3 Approved DwC-A" --> BIODIV
```

---

## 3. Mapping to D4I Fig. 2 (Data Flow and Architecture)

| D4I TDR Element (Anderson, Tsosie et al. 2025, Fig. 2) | Sovereign eDNA PoC Component | Implementation Details |
| :--- | :--- | :--- |
| **Main server on Tribal land (NativeBio)** | Primary Docker Compose / K8s stack (`postgres`, `object-storage`, `backend`, `frontend`, `keycloak`) | Deployed on community-controlled infrastructure. Enforces per-community isolation at both storage prefix (`/communities/{slug}/...`) and database query/policy scope. |
| **Backup server at partner institution via SFTP + SSH key** | `backup-sftp` container (`atmoz/sftp`) + `BackupService` | Authenticated strictly via Ed25519/RSA SSH keypair (passwords disabled). Syncs AES-256-GCM encrypted bundles of `raw/`, `harmonized/`, and `agreements/` per community and logs backup hashes to the ledger. |
| **Security (back end & front end): Keycloak authorization** | `keycloak` container (`quay.io/keycloak/keycloak`) + FastAPI OIDC JWT verifier + React OIDC client | Ships pre-configured realm (`sovereign-edna`) with local accounts for every governance/researcher persona and a Google OAuth Identity Provider configuration. Maps realm/community roles to folder and database permissions. |
| **Community separation & two data zones: Raw vs. Harmonized** | Object storage prefixes `raw/` and `harmonized/` + `datasets.zone_state` | Uploaded FAIRe workbooks and raw ASV/OTU tables land in `raw/`. Harmonized Darwin Core / standardized taxonomy tables live in `harmonized/`. |
| **Harmonization and analysis workspace ("Some data are harmonized")** | `HarmonizationService` (`/api/datasets/{id}/harmonize`) | Strictly opt-in: runs **only** if the community's `data_upload_and_storage` agreement sets `harmonization_Allowed = true` and community mode is not `storage_only`. |
| **Three community participation modes** (Communities 1–4 vs. Community 5) | `Community.participation_mode` codified by Agreement | 1. `storage_only` (virtual storage only; zero research access, hidden from catalogue, never harmonized)<br>2. `research_with_conditions` (listed in catalogue; requires 3-gate review & agreements)<br>3. `available_broadly` (listed in catalogue under standing community conditions; still confined to workspace with raw download disabled). |
| **Agreements as first-class stored objects ("Agreements Set Research Group Permissions")** | `agreements` table + stored PDF/JSON artifacts in Object Storage | Ships all three D4I agreement types:<br>1. `data_upload_and_storage`<br>2. `interconnectivity_security`<br>3. `data_transfer_ownership_and_use` (explicitly binds approved person IDs in a research group to a workspace). |
| **Secured workspaces (Group A / B / C) with per-person approval & download disabled** | `workspaces` + `workspace_memberships` + Workspace UI/API | Researchers never receive raw files. A research group (`Group A`) can have 3 members where only 1 or 2 individuals are approved (`approved_user_ids` in the active agreement). Workspace API returns pre-computed analytical views (richness, ASV read summaries, habitat distributions) with raw export/download blocked. |
| **Public website: lay overview + CDE catalogue only** | Public Portal (`/catalogue`) | Displays plain-language repository overview and, for non-`storage_only` / non-`closed` datasets, lists **only**: dataset title, governing community, sample/detection element counts, FAIRe metadata field names present, collection method summary, and Local Contexts Notices/Labels. Zero coordinates or raw detections are exposed publicly unless a Gate 3 release explicitly publishes coarsened occurrences. |
| **Customized dashboards** | Steward Dashboard & Researcher Portal | Tracks data-use applications across all 3 gates, in-progress and executed agreements, active workspaces, data summaries, and published biodiversity releases. |

---

## 4. Mapping to D4I Fig. 3 (Three-Gate Approval Workflow & Governance Bodies)

```mermaid
flowchart TD
  G1["Gate 1: Initial Research Request\n(1 short paragraph: purpose, key objectives, general approach)"]
  PC{"Program Coordinator\nBrief Fit Review"}
  G1D["Request Denied\n(Stored in Institutional Memory + Ledger)"]
  G2["Gate 2: Detailed Research Request\n(Full methodology, requested datasets, per-person team list,\nduration, benefit-sharing, draft Data Use Agreement)"]
  ADV["Optional Advisory Consultation\n• Data Advisory Group\n• Tribal Advisory Group\n• Tribal Community Engagement Committee (Voting)"]
  DAUC{"Data Access & Use Committee\n(Voting Committee Review)"}
  CHG["Changes Requested\n(Returned to Requester)"]
  TRIBE{"Governing Tribal Nation(s)\n(Final Sovereign Decision)"}
  G2D["Research Denied\n(Stored in Institutional Memory + Ledger)"]
  WS["Research Approved → Secured Workspace Provisioned\n• Preloaded with approved harmonized/permitted data\n• Per-person access enforced via executed Agreement\n• Raw download disabled\n• Researcher submits mandatory Results Report-Back"]
  G3["Gate 3: Research Product Request\n(Graphs, summary tables, figures — OR\nCommunity-Initiated OBIS / GBIF DwC-A Release)"]
  G3REV{"DAUC Review + Governing Tribal Nation\nFinal Product Decision"}
  G3A["Product Approved\n(Payload SHA-256 logged to Ledger;\nTier transforms & TK/BC Labels applied)"]
  G3D["Product Denied\n(Remains inside Workspace)"]

  G1 --> PC
  PC -- "Deny" --> G1D
  PC -- "Approve (Invite Detailed Request)" --> G2
  G2 --> ADV
  ADV --> DAUC
  DAUC -- "Request Changes" --> CHG
  CHG --> G2
  DAUC -- "Deny" --> G2D
  DAUC -- "Recommend Approval" --> TRIBE
  TRIBE -- "Request Changes" --> CHG
  TRIBE -- "Deny" --> G2D
  TRIBE -- "Approve + Execute Agreement" --> WS
  WS --> G3
  G3 --> G3REV
  G3REV -- "Approve" --> G3A
  G3REV -- "Deny" --> G3D
```

### Governance Bodies (Modeled as Data-Driven Queues & Roles, Never Hard-Coded Logic)
1. **Program Coordinator (`program_coordinator`)** — Triages Gate 1 Initial Research Requests for alignment with repository holdings.
2. **Data Access and Use Committee (`data_access_and_use_committee`)** — Voting committee reviewing Gate 2 Detailed Research Requests and Gate 3 Research Product Requests for scientific completeness, policy alignment, and risk.
3. **Tribal Community Engagement Committee (`tribal_community_engagement_committee`)** — Complementary voting committee reviewing community benefit-sharing, reciprocity, and engagement plans.
4. **Data Advisory Group (`data_advisory_group`)** — Non-voting advisory queue providing technical eDNA, bioinformatics, and privacy commentary.
5. **Tribal Advisory Group (`tribal_advisory_group`)** — Non-voting advisory queue providing cultural, ecological, and sovereignty guidance.
6. **Governing Tribal Nation (`data_steward` / `tribal_decision_maker`)** — Holds **ultimate decision-making authority** at Gate 2, Gate 3, dataset policy/tier configuration, OBIS/GBIF release initiation, and unilateral revocation.

---

## 5. Deviations & Adaptations Required for Environmental DNA (eDNA)

While D4I TDR was initially built around RADx-UP biomedical Common Data Elements (CDEs), adapting the architecture to environmental DNA required six deliberate domain extensions. In every case where open-science eDNA conventions conflicted with D4I sovereignty rules, **D4I rules take precedence**:

| Area | D4I Biomedical Baseline | eDNA Adaptation in This PoC | Why eDNA Required This |
| :--- | :--- | :--- | :--- |
| **1. Public Catalogue Metadata** | Lists NIH RADx-UP Common Data Elements (CDEs), element counts, and collection summary. | Lists **FAIRe** (`projectMetadata` + `sampleMetadata`) field names present, sample/ASV counts, target markers (`12S`, `COI`, `16S`), and collection devices (`samp_collect_device`). | FAIRe (NOAA AOML `FAIReSheets`) is the eDNA community equivalent of biomedical CDEs. |
| **2. Indigenous Provenance & Cultural Sensitivity Beyond FAIRe** | Managed via biomedical tribal IRB / agreements. | Extends FAIRe's minimal `informationWithheld` and `dataGeneralization` fields with the **Indigenous Metadata Bundle** (provenance, governing authority, FPIC agreement link) and **Local Contexts TK & BC Labels and Notices**. | FAIRe has no native fields for Indigenous authority, biocultural rights over Digital Sequence Information (DSI), or culturally sacred sampling sites/species. |
| **3. Per-Sample Spatial & Cultural Overrides** | Subject-level biomedical de-identification. | Dataset-level consent tier + **per-sample overrides** for consent tier, cultural sensitivity flag, and coordinate precision (`exact`, `1km_grid`, `10km_grid`, `watershed_centroid`, `withheld`). | A stream survey may have 20 routine monitoring sites and 2 samples near a ceremonial waterfall, ancestral weir, or culturally protected lamprey/salmon spawning ground whose exact coordinates must never be disclosed. |
| **4. Publishing to Global Biodiversity Aggregators (OBIS / GBIF)** | No equivalent public aggregator push in D4I biomedical workflows. | Modeled strictly as a **Gate 3 Research Product Release** that **only the governing community can initiate**. Generates a Darwin Core Archive (`occurrence.txt`, `dna_derived_data.txt`, `eml.xml`, `meta.xml`) transformed by the active policy tier (coordinate coarsening, sample ID stripping, taxon-level aggregation, ASV sequence redaction if configured) and embeds TK/BC Labels in `eml.xml` and `dynamicProperties` per the 2025 GBIF Indigenous Data Governance Task Group pilots. | Open biodiversity portals (OBIS/GBIF) expect Darwin Core + `DNADerivedData`, whereas CARE/D4I require community initiation, Gate 3 review, and transformative coarsening prior to export. |
| **5. Downstream Revocation & Takedown Manifests** | Workspace access can be disabled immediately inside the TDR. | In addition to instant workspace revocation, revoking a dataset tier or release marks downstream OBIS/GBIF exports `revoked` and emits a signed **Takedown Manifest** citing the exact ledger entry, DwC-A SHA-256 hash, `datasetKey`/occurrence IDs, and Local Contexts authority notice. | Once coarsened records are pushed to external aggregators like OBIS/GBIF, sovereignty enforcement requires machine-readable takedown notices tied to cryptographic provenance. |
| **6. Cryptographic Auditability Without Blockchain** | Institutional memory stored in TDR portal database. | Adds an **Ed25519-signed, SHA-256 hash-chained append-only ledger** exportable as JSON and human-readable PDF, verifiable offline via `cli/verify_ledger.py`. | Provides tamper-evident proof of every access, policy change, Gate 1–3 decision, SFTP backup, DwC-A export hash, and revocation without blockchain complexity or energy/token overhead. |
| **7. Optional Federated Catalogue** | Discussed in D4I Box 2 as a future Tribal-hosted pattern ("retains those data in the Tribal Nation... provides a common access point"). | Implements `/api/federation/catalogue` exposing **only** public FAIRe metadata summaries for communities whose `interconnectivity_security` agreement explicitly opts in (`federated_listing = true`). | Enables multi-Tribe watershed discovery while keeping raw and harmonized eDNA databases strictly inside each Tribe's own deployment. |

---

## 6. Security, Storage & Signed Ledger Mechanics

### 6.1 Append-Only Hash-Chained Ledger
Every state-changing governance action or data read/export appends an immutable `LedgerEntry`:
- `sequence_id`: Strictly monotonic integer (`1, 2, ...`).
- `timestamp_utc`: ISO-8601 UTC timestamp.
- `actor_id`, `actor_role`, `community_id`.
- `action_type`: e.g., `DATASET_INGESTED`, `POLICY_UPDATED`, `DATASET_TIER_CHANGED`, `AGREEMENT_EXECUTED`, `GATE1_DECISION`, `GATE2_DECISION`, `WORKSPACE_ACCESSED`, `WORKSPACE_READ_DENIED`, `GATE3_PRODUCT_DECISION`, `DWCA_PUBLISHED`, `BACKUP_SYNCED`, `ACCESS_REVOKED`.
- `target_objects`: JSON list of affected dataset, sample, request, workspace, or release IDs + optional `payload_sha256`.
- `policy_version_id`: Exact version of the community's declarative policy evaluated at that moment.
- `previous_hash`: Hex SHA-256 hash of entry `N - 1` (`"0" * 64` for genesis entry `1`).
- `entry_hash`: `SHA256(canonical_json(sequence_id, timestamp_utc, actor_id, actor_role, community_id, action_type, target_objects, policy_version_id, rationale, previous_hash))`.
- `signature`: Base64 Ed25519 signature over `entry_hash` using the community server's private signing key; verifiable offline with the server's public key via `python backend/cli/verify_ledger.py`.

### 6.2 Container & Cloud Portability
- **Local / On-Premises**: `docker compose up --build` starts PostgreSQL 16, MinIO (S3-compatible object storage), `backup-sftp` (SSH-key SFTP partner backup), Keycloak 26 (OIDC auth), FastAPI backend, and React/Nginx frontend.
- **Cloud Run / Kubernetes**: Stateless `backend` and `frontend` containers configure PostgreSQL (`DATABASE_URL`), S3/GCS (`S3_ENDPOINT_URL`), Keycloak (`KEYCLOAK_URL`), and partner SFTP (`BACKUP_SFTP_HOST`, `BACKUP_SSH_PRIVATE_KEY`) exclusively via 12-factor environment variables.
