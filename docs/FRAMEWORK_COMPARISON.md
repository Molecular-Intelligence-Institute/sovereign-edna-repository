# Indigenous Data Sovereignty Framework Comparison: OCAP® · CARE · NZ Māori (*Te Mana Raraunga* / Adams et al., 2026)

> **Reference Implementation Notice (Non-Adoption Disclaimer)**
>
> This comparison maps principles to technical controls inside an **un-adopted open-source reference PoC** (`sovereign-edna-repository`). No First Nation, *Iwi*, *Hapū*, Tribal Nation, or Indigenous community has adopted or endorsed this repository, and software alone cannot substitute for community law, *tikanga*, Free, Prior, and Informed Consent (FPIC), or legal authority.

---

## 1. Side-by-Side Comparison Grid

| Dimension | **OCAP®** (First Nations, Canada — FNIGC) | **CARE** (Global Indigenous Data Alliance — GIDA) | **NZ Māori System** (*Te Mana Raraunga* & Adams et al., 2026) | **How This Repo Implements It** (Branch `feat/adams-2026-sovereign-ecosystem`) |
| :--- | :--- | :--- | :--- | :--- |
| **Origin & Legal Anchor** | First Nations self-determination in Canada; collective jurisdiction over First Nations data. *(OCAP® is a registered trademark of FNIGC.)* | Global principles designed to complement **FAIR** (*Findable, Accessible, Interoperable, Reusable*) for open-science ecosystems. | *Te Tiriti o Waitangi* (Article II *tino rangatiratanga* over *taonga*, incl. DNA/DSI), *tikanga Māori*, WAI 262 context, and *Te Mana Raraunga* charter. | Un-adopted technical baseline modeling **D4I TDR** (Anderson, Tsosie et al., 2025) + **Adams et al. (2026)** + **Fox (*NEJM* 2020)** benefit-sharing clauses. |
| **Core Pillars** | **O**wnership, **C**ontrol, **A**ccess, **P**ossession | **C**ollective Benefit, **A**uthority to Control, **R**esponsibility, **E**thics | *Rangatiratanga* (authority), *Whakapapa* (relationships/provenance), *Whanaungatanga* (obligations), *Kotahitanga* (collective benefit), *Manaakitanga* (ethical care), *Kaitiakitanga* (stewardship) | Enforced via deny-by-default `community_policies.policy_json`, three-gate human workflow, Local Contexts TK/BC Labels, and Ed25519 hash-chained ledger. |
| **Ownership & Legal Jurisdiction** | Collective **Ownership** by the First Nation (distinct from individual consent). | Data ecosystems respect Indigenous rights, **Authority to Control**, and governance laws. | eDNA and Digital Sequence Information (DSI) of *taonga* species are themselves ***taonga***—never public goods. | Stored D4I `agreements` (`data_upload_and_storage`, `interconnectivity_security`, `data_transfer_ownership_and_use`) retain community ownership; Apache-2.0 applies only to software, never data. |
| **Physical Custody ("Possession")** | Explicit **Possession**: data physically/technically housed under First Nations jurisdiction. | Implicit via **Authority to Control**; allows federated or stewarded repositories. | Walled-garden sovereign infrastructure (e.g., AGDR on NeSI/REANNZ) with *kaitiaki*-permissioned access. | Containerized per-community stack (`postgres`, `minio` `raw/` & `harmonized/` zones, `keycloak`) + AES-256-GCM SFTP backup; researchers **never download raw files**. |
| **Access & Control Mechanisms** | **Control** over every lifecycle stage + **Access** governed solely by First Nations decision makers. | **Authority to Control** via Indigenous governance metadata (e.g., Local Contexts Labels/Notices) and community protocols. | Local *hapori* *kaitiaki* approval + optional pan-*hapori* *rōpū* oversight; **unanimous multi-*rohe* co-consent** for overlapping *mana whenua*. | Pure-data `policy_json` (deny-by-default), 3-gate review (Coordinator → DAUC/Committees → Governing Nation), **per-person** workspace allowlist, and `federated_governance_rules` (`TerritoryCoConsent` + interim placeholder governance). |
| **Secondary Use & Dynamic Consent** | Requires renewed First Nations authorization under **Control**. | **Ethics** & **Authority to Control** mandate ongoing alignment with community values and purpose limitation. | **Mandatory re-consent** for any new research question/data mining, plus **re-confirmation** when *kaitiaki* or research personnel turn over (Adams et al., 2026, p. 6). | `reconsent_rules` + `ReconsentEvent` table; automatically pauses Secured Workspace reads (`403`) whenever `pending_reconsent` exists until re-approved. |
| **Benefit-Sharing & Commercial Use / DSI** | Community determines benefit and protects against unauthorized commercialization. | **Collective Benefit**: inclusive development, equitable outcomes, innovation for community priorities. | **Kotahitanga** / *kaitiakitanga*: equitable benefit from *taonga* DSI, protection from bioprospecting and extractive commercialization. | `benefit_sharing_rules` (default `commercial_use_allowed: false`, `bioprospecting_prohibited: true`, `required_tier: "non_monetary_capacity"` or `"milestone_and_royalty"`), Gate 3 commercialization disclosure, and `BenefitSharingObligation` ledger tracking (also addressing **Fox, *NEJM* 2020**). |
| **Researcher Accountability & Competency** | Community vets researchers through governance/research agreements. | **Responsibility**: positive relationships, expanding Indigenous capacity, grounding work in Indigenous languages/worldviews. | Formal **cultural competency certification** (Adams et al., 2026, Box 1: 6 domains) + **actor-level de-certification** stripping database/compute access. | `certification_rules` + `CulturalCertification` model; Gate 2/workspace gating and local or pan-tribal actor-level revocation (`decertify_actor_and_revoke_access`). |
| **Sensitive Data, Privacy & Reference Libraries** | Community determines what is shared, aggregated, or withheld. | **Ethics** minimizes harm and maximizes benefit; Local Contexts `TK CS` / `BC` labels embedded in public portals. | Exclude sacred sites, quarantine incidental **human DNA** (*tāngata Māori* reads), redact **population-level haplotypes**, and govern a national **eDNA reference library** inside the walled garden. | Per-sample `culturally_sensitive` overrides, spatial coarsening, `privacy_guard_rules` (human DNA quarantine + haplotype redaction), `ReferenceLibrary` access/revocation, and Gate 3 DwC-A with TK/BC Labels in `eml.xml` & `dynamicProperties`. |
| **Auditability & Revocation** | Ongoing right to revoke access and retrieve/destroy data under **Control** & **Possession**. | Accountability through transparent provenance and persistent metadata attribution (**Responsibility**). | Ability for *kaitiaki*/*rōpū* to **revoke** dataset, workspace, and reference-library access (incl. international uses). | One-action revocation (`TakedownManifest`, `410 Gone` on revoked DwC-A) + **Ed25519-signed, SHA-256 hash-chained ledger** verifiable offline via `cli/verify_ledger.py` (no blockchain/energy overhead). |
| **What Software Cannot Replace (Non-Goals)** | Legal sovereignty, nation-to-nation treaties, and First Nations institutional authority. | Community-defined values and structural equity beyond metadata tags. | Whole-of-government eDNA legislation (e.g., HSNO-equivalent), WAI 262 resolution, *kanohi-ki-te-kanohi* trust (*whanaungatanga*), and permanent *kaitiaki* staffing funds. | Explicitly documented as human/legal boundaries in [GAP_ANALYSIS_ADAMS_2026.md](GAP_ANALYSIS_ADAMS_2026.md#5-explicit-non-goals--human-governance-boundaries). |

---

## 2. How the Frameworks Complement Each Other Here

- **OCAP®** is sharpest on **hard sovereignty boundaries** (*Ownership* and *Possession*): who legally holds the data and where it physically sits.
- **CARE** is sharpest on **interoperability with open-science standards** (*FAIR + CARE*): how public-facing metadata (FAIRe, Darwin Core, OBIS/GBIF, Local Contexts) carries community authority and benefit expectations when data *is* shared.
- **The NZ Māori System** (*Te Mana Raraunga* + **Adams et al., 2026**) is sharpest on **eDNA-specific operational ecosystem design**: cultural competency (de)certification, re-consent on secondary use/turnover, two-tier *hapori* + pan-tribal *rōpū* federation, governed reference libraries, human-DNA quarantine, and intra-specific haplotype redaction.
- **Fox / NBDC (D4I TDR, *NEJM* 2020, *Cell* 2022, *Nature Genetics* 2025)** bridges biomedical/genomic governance into **technical architecture and benefit-sharing**: three-gate human review, download-disabled workspaces, anti-extractive commercialization/DSI rules, and tamper-evident auditability (implemented here with an Ed25519 hash-chained ledger rather than Ethereum smart contracts, keeping compute lightweight and aligned with Earth Friendly Computation).

---

## 3. Related Documentation on This Branch

- [GAP_ANALYSIS_ADAMS_2026.md](GAP_ANALYSIS_ADAMS_2026.md) — Detailed gap matrix comparing D4I TDR v0.1 to Adams, Roberts & Wilcox (2026) and live AoNZ infrastructure.
- [POLICY_SCHEMA.md](POLICY_SCHEMA.md) — Full `community_policies.policy_json` schema including `certification_rules`, `reconsent_rules`, `federated_governance_rules`, `privacy_guard_rules`, and `benefit_sharing_rules`.
- [ARCHITECTURE.md](ARCHITECTURE.md) — D4I Fig. 2 & Fig. 3 architecture mapping.

---

## 4. References

### Indigenous Data Sovereignty Frameworks
1. **First Nations Information Governance Centre (FNIGC).** (2014). *Ownership, Control, Access and Possession (OCAP™): The Path to First Nations Information Governance*. Ottawa, ON: FNIGC. *(See also FNIGC, 2014, "Barriers and Levers for the Implementation of OCAP™", The International Indigenous Policy Journal.)*
2. **Carroll, S. R., Garba, I., Figueroa-Rodríguez, O. L., Holbrook, J., Lovett, R., Materechera, S., Parsons, M., Raseroka, K., Rodriguez-Lonebear, D., Rowe, R., Sara, R., Walker, J. D., Anderson, J., & Hudson, M.** (2020). The CARE Principles for Indigenous Data Governance. *Data Science Journal*, 19(1), 43. <https://doi.org/10.5334/dsj-2020-043>
3. **Te Mana Raraunga.** (2018). *Principles of Māori Data Sovereignty* (Brief #1, October 2018). Māori Data Sovereignty Network. [PDF (University of Otago Repository)](https://www.otago.ac.nz/__data/assets/pdf_file/0014/321044/tmr-maori-data-sovereignty-principles-october-2018-832194.pdf)

### Genomic Data Sovereignty, Benefit-Sharing & Tribal Data Repositories
4. **Fox, K.** (2020). The Illusion of Inclusion — The "All of Us" Research Program and Indigenous Peoples' DNA. *New England Journal of Medicine*, 383(5), 411–413. <https://doi.org/10.1056/NEJMp1915987>
5. **Mackey, T. K., Calac, A. J., Chenna Keshava, B. S., Yracheta, J., Tsosie, K. S., & Fox, K.** (2022). Establishing a blockchain-enabled Indigenous data sovereignty framework for genomic data. *Cell*, 185(15), 2626–2631. <https://doi.org/10.1016/j.cell.2022.06.030>
6. **Anderson, M. Z., Tsosie, K. S., et al.** (2025). A Tribal data repository to advance Indigenous health and sovereignty. *Nature Genetics*, 57(11), 2614–2619. <https://doi.org/10.1038/s41588-025-02382-0>
7. **Mackey, T., Calac, A. J., McMann, T. J., Miyachi, K., Hurst, S., Fox, K., Dillabaugh, B., Dhein, K., Ducheneaux, G., & Yracheta, J.** (2026). Development of a Blockchain-Based Platform to Enable Indigenous Data Sovereignty and Shared Research Participation With Indigenous Communities: Technology Prototyping and Community Engagement Study. *Journal of Medical Internet Research (JMIR)* (published July 28, 2026). <https://doi.org/10.2196/90247>

### Environmental DNA (eDNA) Governance in Aotearoa New Zealand
8. **Adams, C. I. M., Roberts, M. R., & Wilcox, P. L.** (2026). An Indigenously-designed ecosystem for environmental DNA research and application in Aotearoa New Zealand. *Authorea preprint* (posted February 12, 2026; not yet peer-reviewed). <https://doi.org/10.22541/au.177091749.97336900/v1>
   - Supporting Aotearoa NZ citations referenced in [GAP_ANALYSIS_ADAMS_2026.md](GAP_ANALYSIS_ADAMS_2026.md): Adams et al. (2022), Fantinato et al. (2022), Te Aika et al. (2023), Hansford & MacDonald (2024), Dhami et al. (2025), and Rye et al. (2025).

