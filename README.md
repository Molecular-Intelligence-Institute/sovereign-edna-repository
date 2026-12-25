# Sovereign eDNA Data Repository — Reference Proof of Concept

> **Important Statement: Un-Adopted Reference Implementation & Co-Design Baseline**
>
> Anderson, Tsosie et al. (*"A Tribal data repository to advance Indigenous health and sovereignty,"* *Nature Genetics* 57, 2614–2619, 2025) explicitly warn that repositories built first by outsiders and offered to Tribal Nations afterwards reproduce the extractive pattern the **D4I Tribal Data Repository (TDR)** was created to reverse.
>
> - **No Tribal Nation or Indigenous community has adopted or endorsed this repository.**
> - **Every governance default, consent tier, committee queue, and agreement template in this codebase is a placeholder** meant to be co-designed, amended, or replaced by a governing community under its own laws and protocols.
> - **The seed community (*Tidelands Salmon & Creek Stewardship Council*) and its two eDNA datasets (~42 samples) are entirely fictional.**

---

## What This Proof of Concept Demonstrates

This containerized platform — developed as an open-source reference architecture with the [Molecular Intelligence Institute (MII)](https://molecular-intelligence.org) — adapts the **D4I Tribal Data Repository** architecture (Native BioData Consortium / ASU / UW–Madison et al., 2025) and a community-hosted containerized deployment model to **environmental DNA (eDNA)**:

1. **Sovereign Deployment & Two-Server Topology (D4I Fig. 2)**:
   - Primary community-hosted stack (`postgres`, `minio` S3 object storage separated into per-community `raw/` and `harmonized/` zones, `keycloak`, `backend`, `frontend`).
   - Secondary partner-institution encrypted backup server (`backup-sftp`) reached strictly over **SFTP with Ed25519 SSH keys**, receiving **AES-256-GCM encrypted** snapshots of raw data, harmonized data, and stored agreements.
2. **Keycloak Authorization (Front-End & API)**:
   - Pre-configured `sovereign-edna` realm with local role-mapped accounts and a **Google OAuth** Identity Provider (`google`), plus a rapid walkthrough persona switcher.
3. **Pure-Data Policy Engine (Deny-by-Default)**:
   - All participation modes (`storage_only`, `research_with_conditions`, `available_broadly`), the four default consent tiers (`closed`, `request`, `derived_only`, `open_with_attribution`), coordinate coarsening rules, and cultural protection overrides live as versioned JSON in PostgreSQL (`community_policies`) — editable at runtime without a deploy.
4. **Agreements, Secured Workspaces & Per-Person Access (D4I Fig. 2)**:
   - Ships all three D4I agreement types as stored objects (`data_upload_and_storage`, `interconnectivity_security`, `data_transfer_ownership_and_use`).
   - Researchers **never download raw data**. Approved projects receive a download-disabled **Secured Virtual Workspace** where access is enforced **per individual** (e.g., Dr. Maya Lin in `Group A` is approved while her `Group A` colleague Dr. Evan Ross is blocked and logged).
5. **Three-Gate Approval Workflow & Governance Queues (D4I Fig. 3)**:
   - **Gate 1 (Initial Research Request)**: 1-paragraph fit check reviewed by Program Coordinators.
   - **Gate 2 (Detailed Research Request)**: Reviewed by the **Data Access and Use Committee (DAUC)** (with input from the Tribal Community Engagement Committee, Data Advisory Group, and Tribal Advisory Group), followed by the **final binding decision of the Governing Tribal Nation**.
   - **Gate 3 (Research Product Request)**: Every workspace chart/table — **and every community-initiated OBIS or GBIF biodiversity release** — must pass DAUC review and final Tribal Nation approval before leaving the repository. Researchers also submit mandatory **Results Reports Back** stored as institutional memory.
6. **FAIRe + Indigenous Metadata Bundle + Local Contexts + OBIS/GBIF DwC-A**:
   - Ingests and validates **NOAA AOML FAIReSheets** `.xlsx` workbooks (`projectMetadata`, `sampleMetadata`, `detections`).
   - Attaches **Indigenous Metadata Bundle** fields and **Local Contexts TK & BC Labels**.
   - Generates Darwin Core Archives (`occurrence.txt`, `dna_derived_data.txt`, `eml.xml`, `meta.xml`) applying tier transforms (10 km coordinate coarsening, sample ID stripping, taxon aggregation, sacred site exclusion) and embeds TK/BC Labels in both `eml.xml` and record-level `dynamicProperties` per the **2025 GBIF Indigenous Data Governance Task Group pilots**.
7. **Revocation & Signed Hash-Chained Ledger (No Blockchain)**:
   - One-action revocation marks downstream releases `revoked`, blocks DwC-A downloads (`410 Gone`), updates workspaces, and emits a signed **Takedown Manifest**.
   - Every access, denial, decision, backup, and export SHA-256 hash is appended to an **Ed25519-signed, SHA-256 hash-chained ledger**, verifiable offline via CLI and exportable as JSON and PDF.

---

## Documentation & Deliverables

| Deliverable | Location |
| :--- | :--- |
| **1. Running App & Scripted Walkthrough** | `docker-compose.yml` + this `README.md` |
| **2. Architecture & D4I Fig. 2 / Fig. 3 Mapping** | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) |
| **3. Declarative Policy Schema & 4 Default Tiers** | [`docs/POLICY_SCHEMA.md`](docs/POLICY_SCHEMA.md) |
| **4. Ledger Verification CLI & Sample Audit Report** | [`backend/cli/verify_ledger.py`](backend/cli/verify_ledger.py), [`docs/SAMPLE_AUDIT_REPORT.pdf`](docs/SAMPLE_AUDIT_REPORT.pdf), [`docs/SAMPLE_LEDGER_EXPORT.json`](docs/SAMPLE_LEDGER_EXPORT.json) |
| **5. Automated Test Suite (`pytest`)** | [`backend/tests/test_sovereign_repository.py`](backend/tests/test_sovereign_repository.py) |
| **6. Data Upload, Update Tracking & Role Visibility Guide** | [`docs/USER_AND_UPLOAD_GUIDE.md`](docs/USER_AND_UPLOAD_GUIDE.md) |
| **7. OCAP® / CARE / NZ Māori Framework Comparison Grid** | [`docs/FRAMEWORK_COMPARISON.md`](docs/FRAMEWORK_COMPARISON.md) |

---

## One-Command Local Startup

Generate a local development SSH keypair for the partner SFTP backup container (keys are gitignored and never committed), then launch the full stack:

```bash
./scripts/init-dev-keys.sh
docker compose up --build -d
```

Once started:
- **Community Dashboard & Researcher Portal**: http://localhost:3000
- **Policy-Enforced FastAPI Docs (OpenAPI)**: http://localhost:8000/docs
- **Keycloak OIDC Console & Realm (`sovereign-edna`)**: http://localhost:8081 (Admin: `admin` / `admin_sovereign_dev`)
- **S3 Object Storage (`object-storage` — Raw / Harmonized / Agreements / Releases)**: http://localhost:9090
- **Partner Encrypted SFTP Server**: `sftp -P 2222 -i infra/sftp/sftp_backup_ed25519 partnerbackup@localhost`

### Pre-Configured Keycloak & Walkthrough Accounts (Password: `sovereign123`)

| Username | Persona & Governance Role |
| :--- | :--- |
| `steward_nadia` | **Nadia Tahoma** — Community Data Steward & Governing Tribal Decision Maker |
| `reviewer_caleb` | **Caleb Squally** — Tribal Reviewer & Tribal Advisory Group (TAG) Advisor |
| `viewer_iris` | **Iris Kitsap** — Community Fisheries Biologist (Internal Viewer) |
| `coordinator_jordan` | **Jordan Reyes** — TDR Program Coordinator (Gate 1 Reviewer) |
| `dauc_leilani` | **Dr. Leilani Kealoha** — Data Access & Use Committee (DAUC) Voting Chair |
| `researcher_maya` | **Dr. Maya Lin** — `Group A` Principal Investigator (**Approved** per-person workspace access) |
| `researcher_evan` | **Dr. Evan Ross** — `Group A` Colleague (**Not approved**; demonstrates per-person denial) |
| `researcher_samira` | **Dr. Samira Patel** — `Group B` External Researcher Applicant |

*(To enable live Google OAuth sign-in through Keycloak, pass `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` in `.env` before `docker compose up`.)*

---

## Scripted End-to-End Demo Walkthrough (5 Minutes)

1. **Steward Overview & Encrypted Partner Backup (`steward_nadia`)**
   - Open http://localhost:3000 (defaults to **Nadia Tahoma — Data Steward**).
   - Review the two seeded datasets (**22 freshwater stream samples** + **20 estuary samples** = **42 samples**, with **3 culturally sensitive stations** restricted), stored D4I Agreements, and verified Ledger status.
   - Click **Sync Encrypted Backup** to push a fresh AES-256-GCM archive over Ed25519 SSH-key SFTP to `backup-sftp`.
2. **Side-by-Side Community vs. Public Map**
   - Open the **Community vs. Public Map** tab.
   - Select *Tidelands Eelgrass & Smelt Estuary eDNA Monitoring* (`open_with_attribution`): compare the 20 exact GPS pins on the left against the 10 km coarsened grid on the right — and verify ancestral clam garden station `EST-S14` is **completely hidden** from public view.
   - Switch to *Upper Cedar-Fall Creek Salmonid & Lamprey Survey* (`request`): verify **zero coordinates** are shown publicly while sacred pools `FW-S07` and `FW-S18` are highlighted in amber internally.
3. **FAIReSheets Workbook Ingest & Per-Dataset Controls**
   - Open **Datasets & FAIRe Ingest**.
   - Click **Download Sample FAIReSheets .xlsx**, then upload it via the **Register New eDNA Dataset** form to validate mandatory FAIRe terms and store the raw workbook under `communities/tidelands-creek-demo/raw/`.
4. **Public Lay Catalogue & Per-Person Workspace Enforcement**
   - Switch **Viewing as** in the top-right bar to **Public Visitor (Unauthenticated)**: confirm only dataset summaries, element counts, FAIRe field names, collection methods, and TK/BC Labels are visible.
   - Switch to **Dr. Maya Lin (`Group A` — Approved Researcher)** → click **Enter Secured Workspace** to inspect salmonid richness and habitat matrices with download disabled. Click **Test Raw File Download (Blocked)** to verify raw `.xlsx` download returns `403` and logs `RAW_DOWNLOAD_DENIED`.
   - Switch to **Dr. Evan Ross (`Group A` — Unapproved Colleague)** → click **Enter Secured Workspace**: verify per-person enforcement blocks him (`403`) and logs `WORKSPACE_ACCESS_DENIED` even though he belongs to `Group A`.
5. **Three-Gate Approval & Community-Initiated OBIS/GBIF Publishing**
   - Switch back to **Nadia Tahoma (`steward_nadia`)** → in **3-Gate Review Inbox**, approve `Group B`'s Gate 2 request (selecting individual team members) to automatically execute a `data_transfer_ownership_and_use` agreement and provision their workspace.
   - In **Steward Overview**, click **Inspect DwC-A .zip** on the Gate-3-approved Estuary release to inspect `occurrence.txt`, `dna_derived_data.txt`, `eml.xml`, and `meta.xml` with coarsened coordinates and Local Contexts `BC_P` / `TK_A` labels.
6. **Revocation, Takedown Manifest & Signed Ledger Verification**
   - In **Datasets & FAIRe Ingest**, enter a revocation reason on the Estuary dataset and click **Revoke & Takedown**. Confirm the published release turns `revoked` and a signed **Takedown Manifest** appears in **Steward Overview**.
   - Open **Signed Audit Ledger** to inspect the hash-chained entries and click **Download PDF Audit Report** or verify from the terminal:
     ```bash
     docker compose exec backend python cli/verify_ledger.py --from-db
     ```

---

## Running Tests & Offline CLI Verification Locally

```bash
# Run the full automated test suite (deny-by-default, tier transforms, revocation, ledger tamper detection, 3-gate workflow)
cd backend
pytest -v

# Verify an exported ledger JSON offline (returns exit code 0 when intact, 1 if tampered)
python cli/verify_ledger.py --input ../docs/SAMPLE_LEDGER_EXPORT.json
```

---

## Deploying to Cloud Run or Kubernetes

Both `backend` and `frontend` are stateless 12-factor containers:
- **Cloud Run**: Deploy `backend/Dockerfile` with Cloud SQL for PostgreSQL (`DATABASE_URL`), GCS S3-interoperability (`S3_ENDPOINT_URL=https://storage.googleapis.com`), Secret Manager-mounted `LEDGER_KEYS_DIR` / `BACKUP_SFTP_PRIVATE_KEY_PATH`, and managed Keycloak (`KEYCLOAK_PUBLIC_URL`).
- **Kubernetes (Tribal On-Premises or Sovereign Cloud)**: Translate `docker-compose.yml` services into `StatefulSet`s (`postgres`, `minio`, `keycloak`) and `Deployment`s (`backend`, `frontend`), keeping volumes inside Tribal hardware jurisdiction and pointing `BACKUP_SFTP_HOST` to the partner institution's SSH-key SFTP endpoint.

---

## License

Code and documentation in this reference implementation are licensed under the [Apache License 2.0](LICENSE). Open-source licensing applies strictly to the software and documentation—never to any community's data, which remains governed exclusively by the owning community's laws and protocols.
