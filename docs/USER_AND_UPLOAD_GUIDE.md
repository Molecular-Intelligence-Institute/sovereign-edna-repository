# Data Source Upload, Update Tracking & Role Visibility Guide

This guide explains:
1. **How to upload a new eDNA data source** (via the Web Dashboard or API)
2. **Every worksheet and field your workbook needs** (FAIRe + Sovereignty / Local Contexts metadata)
3. **Where on the dashboard to see what has been updated**
4. **What an Admin / Data Steward can see vs. what Reviewers, Researchers, and Public Users can see**

---

## 1. How to Upload a New eDNA Data Source

Only a **Community Data Steward / Admin** (e.g., `steward_nadia`) can register a new data source.

### Option A — Upload via the Web Dashboard (`http://localhost:3000`)
1. Open **http://localhost:3000** and ensure **Viewing as** (top-right) is set to **`Nadia Tahoma (Data Steward)`** (or sign in via **Keycloak Login** as `steward_nadia` / `sovereign123`).
2. Click the **`Datasets & FAIRe Ingest`** tab.
3. Scroll to the bottom card: **`Register New eDNA Dataset (FAIReSheets Workbook Ingest)`**.
4. *(Optional starter file)* Click **`Download Sample FAIReSheets .xlsx`** to get a ready-to-edit Excel workbook (`FAIReSheets_Community_Template.xlsx`) formatted to the NOAA AOML `FAIReSheets` layout.
5. Select your `.xlsx` file and choose its initial governance settings:
   - **Initial Consent Tier**:
     - `Closed — Community Only` *(recommended safest starting point)*
     - `Request — Reviewed Access`
     - `Derived Only`
     - `Open with Attribution`
   - **Local Contexts Label Codes**: comma-separated codes such as `BC_P,BC_CV,TK_A,TK_CS,TK_NC`.
   - **Validate only** *(checkbox)*:
     - Leave **checked** first if you want a dry-run FAIRe completeness and gap report without saving to the database.
     - Leave **unchecked** and click **`Ingest`** to validate, store the raw `.xlsx` in your community's isolated S3 zone (`communities/{community_slug}/raw/`), populate PostgreSQL, and sign a `DATASET_INGESTED` entry in the ledger.

### Option B — Upload via Command Line (`curl`)
```bash
# 1. Download the sample FAIReSheets workbook template
curl -fsSL http://localhost:3000/api/datasets/template/fairesheets.xlsx -o my_survey.xlsx

# 2. Validate & ingest as Community Data Steward
curl -X POST http://localhost:3000/api/datasets/ingest-faire \
  -H "X-Demo-User: steward_nadia" \
  -F "workbook=@my_survey.xlsx" \
  -F "community_id=comm-tcsc-fictional" \
  -F "consent_tier=request" \
  -F "sovereignty_label=Tribal Sovereign Data — CARE & OCAP Governed" \
  -F "tk_bc_label_codes=BC_P,BC_CV,TK_A,TK_CS" \
  -F "validate_only=false"
```

---

## 2. What Information Your Data Source Needs

The repository expects a **single `.xlsx` Excel workbook** with **three worksheets** matching the NOAA AOML `FAIReSheets` standard plus an ASV/OTU detections sheet:

### Sheet 1: `projectMetadata` (2 columns: `term_name`, `project_level`)
Each row defines one study-level FAIRe term:

| `term_name` | Required? | Description / Example |
| :--- | :--- | :--- |
| `project_id` | **Mandatory** | Unique dataset ID across the repository (e.g., `TCSC-NEW-2026-16S`) |
| `project_name` | **Mandatory** | Human-readable study title (e.g., `Headwater Tributary eDNA Check`) |
| `project_contact` | **Mandatory** | Steward or lead contact (e.g., `Nadia Tahoma <steward@example.org>`) |
| `checkls_ver` | **Mandatory** | FAIRe checklist version (e.g., `FAIRe-NOAA-v1.0.2`) |
| `assay_name` | **Mandatory** | Marker assay identifier (e.g., `MiFish-U-12S`, `Leray-XT-COI`) |
| `assay_type` | **Mandatory** | Workflow type (e.g., `metabarcoding`) |
| `target_gene` | **Mandatory** | Genetic locus targeted (e.g., `12S rRNA`, `COI`, `16S rRNA`) |
| `pcr_primer_forward` | **Mandatory** | Forward PCR primer sequence (`5'→3'`) |
| `pcr_primer_reverse` | **Mandatory** | Reverse PCR primer sequence (`5'→3'`) |
| `sop` | Recommended | Protocol URL or DOI |
| `otu_db` | Recommended | Taxonomic reference database used (e.g., `MitoFish + Local Voucher v4`) |
| `otu_class_appr` | Recommended | Clustering / denoising method (e.g., `DADA2 exact ASV`) |
| `seq_meth` | Recommended | Sequencing instrument (e.g., `Illumina MiSeq`) |

### Sheet 2: `sampleMetadata` (1 row per physical water/sediment sample)

| Column Header | Required? | Description / Example |
| :--- | :--- | :--- |
| `samp_name` | **Mandatory** | Unique sample station ID (must match `detections.samp_name`, e.g., `TRIB-01`) |
| `eventDate` | **Mandatory** | Collection date in ISO-8601 format (`YYYY-MM-DD`, e.g., `2026-10-04`) |
| `decimalLatitude` | **Mandatory** | WGS84 latitude in decimal degrees (e.g., `47.1421`) |
| `decimalLongitude` | **Mandatory** | WGS84 longitude in decimal degrees (e.g., `-122.6512`) |
| `geo_loc_name` | **Mandatory** | INSDC-style locality (`Country: Region, Site`, e.g., `USA: Cedar-Fall Fork`) |
| `env_broad_scale` | **Mandatory** | Biome ENVO term (e.g., `freshwater river biome [ENVO:01000253]`) |
| `env_local_scale` | **Mandatory** | Local feature ENVO term (e.g., `spring pool [ENVO:00000027]`) |
| `env_medium` | **Mandatory** | Sampled medium ENVO term (e.g., `river water [ENVO:00002011]`) |
| `samp_collect_device` | **Mandatory** | Collection gear/filter (e.g., `Sterivex 0.22um capsule`) |
| `habitat` | Optional | Plain-language micro-habitat (e.g., `cold spring pool`) |
| `samp_vol_we_dna_ext` | Optional | Filtered water volume in mL (e.g., `1000.0`) |
| `informationWithheld` | Cultural Flag | **Auto-protection trigger:** Any sample with non-empty `informationWithheld` (e.g., `"Sacred cedar seep coordinates withheld"`) is automatically flagged `culturally_sensitive = true` with external coordinates set to `withheld`! |
| `dataGeneralization` | Optional | Note on coordinate coarsening |

### Sheet 3: `detections` (or `taxaRaw` — 1 row per sample × ASV detection)

| Column Header | Required? | Description / Example |
| :--- | :--- | :--- |
| `samp_name` | **Mandatory** | Must match an existing `samp_name` in `sampleMetadata` (orphan rows fail validation) |
| `asv_id` | **Mandatory** | Amplicon Sequence Variant or OTU ID (e.g., `ASV_16S_01`) |
| `scientific_name` | **Mandatory** | Assigned taxon name (e.g., `Oncorhynchus kisutch`) |
| `read_count` | **Mandatory** | Integer sequence read count (e.g., `2140`) |
| `confidence` | **Mandatory** | Assignment confidence `0.0–1.0` (e.g., `0.99`) |
| `dna_sequence` | **Mandatory** | Amplicon nucleotide sequence (`A/C/G/T`) |
| `vernacular_name` | Optional | Common / community name (e.g., `Coho salmon`) |

---

## 3. Dashboard Views to See What's Been Updated

Once a dataset is uploaded or any rule/request changes, you can track updates in four places on **http://localhost:3000**:

1. **`Steward Overview` → `Registered Data Sources & Latest Status`**:
   - Shows every dataset's current consent tier badge, sample & ASV counts, storage zone (`Raw Only` vs. `Raw + Harmonized`), and its **`Latest update`** note.
2. **`Steward Overview` → `What's Been Updated (Live Activity Feed)`**:
   - Real-time feed of the latest 8 actions across the repository (`DATASET_INGESTED`, `DATASET_HARMONIZED`, `DATASET_GOVERNANCE_UPDATED`, `SAMPLE_SOVEREIGNTY_OVERRIDE_UPDATED`, `GATE2_APPROVED_WORKSPACE_PROVISIONED`, `RAW_DOWNLOAD_DENIED`, `DWCA_PUBLISHED_OBIS_GBIF`, `DATASET_ACCESS_AND_RELEASES_REVOKED`, `ENCRYPTED_PARTNER_BACKUP_SYNCED`).
3. **`Signed Audit Ledger` Tab**:
   - Filterable by action type (e.g., select `DATASET_INGESTED` or `DATASET_GOVERNANCE_UPDATED`) or free-text search, displaying full timestamps, actor names/roles, policy versions, SHA-256 hashes, Ed25519 signatures, and one-click **JSON** / **PDF Audit Report** exports.
4. **`Community vs. Public Map` Tab**:
   - Immediately reflects any newly uploaded dataset or consent-tier/sample-sensitivity edit side by side (exact internal pins on the left vs. coarsened or withheld public view on the right).

---

## 4. What Can an Admin See vs. What Can Other Users See?

The UI includes an **`Active Role View`** banner at the top of every page summarizing your current permissions. Here is the complete breakdown enforced by the backend Policy Engine:

| Capability / Screen | Admin / Community Data Steward (`steward_nadia`) | Community Internal Viewer (`viewer_iris`) | Committee / Coordinator Reviewer (`coordinator_jordan`, `dauc_leilani`) | Approved Workspace Researcher (`researcher_maya`, Group A) | Unapproved Researcher (`researcher_evan`, Group A colleague; `researcher_samira`) | Public Visitor (Unauthenticated) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Public Lay Catalogue** (counts, FAIRe field names, how collected, TK/BC Labels) | Yes | Yes | Yes | Yes | Yes | **Yes (Only this!)** |
| **Upload / Register FAIRe `.xlsx` Data Sources** | **Yes** | No (`403`) | No (`403`) | No (`403`) | No (`403`) | No (`401`) |
| **Download Raw `.xlsx` Files** | **Yes** (logged) | No (`403`) | No (`403`) | **No — Blocked (`403`) & logged** | **No — Blocked (`403`) & logged** | No (`403`) |
| **View Exact GPS Coordinates & Sacred Site Notes** | **Yes** (Side-by-Side Map + Sample Table) | **Yes** (Read-only) | No (`403`) | **No** (sees coarsened `1 km` / `10 km` workspace stations; sacred `closed` sites stripped) | No (`403`) | **No** (zero coordinates in catalogue) |
| **Change Consent Tiers, Sample Sensitivity, Mode & JSON Policy** | **Yes** (at runtime, no deploy) | No (`403`) | No (`403`) | No (`403`) | No (`403`) | No (`401`) |
| **Submit Gate 1 & Gate 2 Data-Use Requests** | Yes | Yes | Yes | **Yes** | **Yes** | Must sign in first |
| **Review Gate 1 / Gate 2 / Gate 3 Queue** | **Yes** (**Final binding Tribal decision** + per-person checkboxes) | Read-only | **Yes** (Coordinator triages Gate 1; DAUC votes on Gate 2 & Gate 3) | Sees own group's request status only | Sees own group's request status only | No |
| **Enter Secured Virtual Workspace** | Yes | No | No | **Yes** (taxonomic & habitat summaries, download disabled, report results back) | **No — Blocked (`403`) & logged** (even if in `Group A`!) | No |
| **Initiate OBIS / GBIF Darwin Core Release** | **Yes** (starts Gate 3 review) | No (`403`) | No (`403`) | **No (`403`)** (can only request workspace chart/table export) | No (`403`) | No |
| **Revoke Access & Issue Takedown Manifests** | **Yes** | No (`403`) | No (`403`) | No (`403`) | No (`403`) | No |
| **Inspect & Export Signed Audit Ledger (JSON / PDF)** | **Yes** | **Yes** | **Yes** | No (`403`) | No (`403`) | No |
