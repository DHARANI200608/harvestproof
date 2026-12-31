---
title: HarvestProof
emoji: 🌾
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

<p align="center">
  <img src="assets/harvestproof-banner.png" alt="HarvestProof — AI-Powered Crop Damage Assessment and Evidence Verification System" width="100%" />
</p>

<h1 align="center">HarvestProof</h1>
<p align="center">
  <strong>AI-Powered Crop Damage Assessment &amp; Evidence Verification System</strong>
</p>
<p align="center">
  Tamper-evident evidence trails, explainable AI risk signals, damage-aware weather checks, human-in-the-loop workflows, and simulated payout tracking for crop damage claims in Tamil Nadu.
</p>

<p align="center">
  <a href="https://harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app/">
    <img src="https://img.shields.io/badge/Live%20App-Streamlit%20Cloud-1F4D3A?style=for-the-badge&logo=streamlit&logoColor=white" alt="Live App" />
  </a>
  <a href="https://github.com/DHARANI200608/harvestproof">
    <img src="https://img.shields.io/badge/GitHub-DHARANI200608%2Fharvestproof-245530?style=for-the-badge&logo=github&logoColor=white" alt="GitHub Repository" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.13-2E6F40?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.13" />
  <img src="https://img.shields.io/badge/PyTorch-2.15%20CPU-3F7D4E?style=for-the-badge&logo=pytorch&logoColor=white" alt="PyTorch CPU" />
  <img src="https://img.shields.io/badge/CLIP-ViT--B%2F32-4B8B5C?style=for-the-badge&logo=huggingface&logoColor=white" alt="CLIP ViT-B/32" />
  <img src="https://img.shields.io/badge/Database-SQLite-1F4D3A?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/Weather-Open--Meteo-3B7A57?style=for-the-badge" alt="Open-Meteo" />
  <img src="https://img.shields.io/badge/PDF%20%26%20QR-ReportLab-2E6F40?style=for-the-badge" alt="ReportLab PDF" />
</p>

> **Honest Decision-Support Boundary:** HarvestProof provides **risk signals only**. Automated CLIP classifications, HSV color indicators, duplicate flags, and Open-Meteo rainfall checks are **never final proof** of fraud or loss — **human officers and insurers make all final decisions**. Payout tracking is **SIMULATED** (`Simulated - a real deployment would connect to a bank / DBT API`); no real money moves and only the **last 4 digits** of bank account numbers are stored (masked as `XXXXXX1234`).

---

## Table of Contents

- [1. Project Overview](#1-project-overview)
- [2. Problem Statement](#2-problem-statement)
- [3. Proposed Solution](#3-proposed-solution)
- [4. Key Features](#4-key-features)
- [5. Five User Roles](#5-five-user-roles)
- [6. System Architecture](#6-system-architecture)
- [7. Technology Stack](#7-technology-stack)
- [8. AI/ML Implementation Using CLIP](#8-aiml-implementation-using-clip)
- [9. Image Duplicate Detection](#9-image-duplicate-detection)
- [10. SHA-256 Evidence Verification](#10-sha-256-evidence-verification)
- [11. Open-Meteo Weather Integration](#11-open-meteo-weather-integration)
- [12. Drought and Flood Review Signals](#12-drought-and-flood-review-signals)
- [13. Evidence Scoring](#13-evidence-scoring)
- [14. Claim Verification Workflow](#14-claim-verification-workflow)
- [15. Recovery vs Replanting Advisor](#15-recovery-vs-replanting-advisor)
- [16. Database Structure](#16-database-structure)
- [17. Installation Instructions](#17-installation-instructions)
- [18. Local Execution & Testing](#18-local-execution--testing)
- [19. Live Deployment](#19-live-deployment)
- [20. Limitations](#20-limitations)
- [21. Future Enhancements](#21-future-enhancements)
- [22. Screenshots](#22-screenshots)
- [23. Developer Information](#23-developer-information)

---

## 1. Project Overview

**HarvestProof** is an end-to-end agricultural evidence-verification and crop-damage claim-tracking platform designed around flood, drought, and pest loss scenarios faced by farmers in Tamil Nadu. It connects five role-isolated portals — **Farmer**, **Agriculture Officer**, **Insurer**, **Senior Approver**, and **System Admin** — over a single auditable SQLite database, pairing guided field photography with explainable AI signals, multi-signal reuse checks, rainfall cross-checks, immutable SHA-256 evidence snapshots, QR-coded PDF dossiers, and simulated payout tracking.

| Detail | Value |
| --- | --- |
| **Live App** | [harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app](https://harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app/) |
| **GitHub Repo** | [github.com/DHARANI200608/harvestproof](https://github.com/DHARANI200608/harvestproof) |
| **Domain** | Artificial Intelligence &amp; Machine Learning (AgriTech) |
| **Primary Stack** | Python 3.13, Streamlit, SQLite, PyTorch (CPU), CLIP ViT-B/32, OpenCV, Open-Meteo, ReportLab |
| **Language Support** | English &amp; Tamil script toggle via `i18n.py` |

---

## 2. Problem Statement

Farmers in Tamil Nadu frequently lose crops to floods, droughts, and pest outbreaks, yet claim processing faces four recurring gaps:
1. **Weak or unclear evidence:** Farmers are rarely told what angles, photo counts, lighting, or dates reviewers need.
2. **Slow, opaque verification:** Officers review large claim queues manually without structured triage for potentially reused or manipulated photos.
3. **Silent stalls &amp; no visibility:** Claims often sit in review with no status timeline, no pending-duration alert, and no clear explanation when more evidence is needed or a claim is rejected.
4. **Disconnected recovery &amp; payout clarity:** After damage occurs, farmers lack structured visibility into payout steps and verified local contingency guidance.

---

## 3. Proposed Solution

HarvestProof addresses these gaps with a transparent, human-controlled verification pipeline:
- Guides farmers to submit **five standardized field angles** (`NE Corner`, `NW Corner`, `SE Corner`, `SW Corner`, `Close-up`) with pre-submission **Evidence Coach** checks.
- Generates **explainable, non-destructive risk signals** (CLIP zero-shot classification, HSV affected-area indicator, multi-signal duplicate detection, EXIF date/GPS notes, 72-hour reporting status, and Open-Meteo rainfall cross-checks).
- Keeps **every claim moving through explicit logged stages** — with mandatory reasons, `Pending too long` flags, automatic escalation thresholds, one-time appeals, and locked final decisions.
- Seals submission evidence with a **v2 SHA-256 snapshot hash** plus a **separate workflow audit trail hash chain**, exported as a **ReportLab PDF with QR code**.
- Tracks **simulated payouts** using masked bank profiles (`XXXXXX1234` — last 4 digits only).

---

## 4. Key Features

- **Five-Angle Guided Claim Capture:** `CAPTURE_MODE = "upload"` default (`jpg`, `jpeg`, `png`, `webp`) with an in-app **Upload from gallery / Live camera** toggle (`TEST_MODE` alias kept for compatibility).
- **Evidence Coach (`quality.py`):** Pre-save checks for photo count, resolution (`>= 400×300 px`), brightness (`45–215`), blur (gradient edge variance `>= 35.0`), and duplicate slots.
- **EXIF Date &amp; GPS Review Flags (`farmer.py`):** Reads original upload bytes and logs EXIF date presence/match (within 3 days of damage date) and GPS presence in `photos.quality_note`. Missing EXIF is **only a review flag, never an automatic rejection**.
- **Village Location Finder:** One-click Open-Meteo geocoding lookup on both **Submit Claim** and **Storm-Ready Baseline**, with graceful offline fallback to manual latitude/longitude and a Google Maps check link.
- **72-Hour Reporting Window (`deadline.py`):** Live countdown and `On time` / `Urgent` (`< 24 hrs`) / `Late` status based on IST/UTC timestamps.
- **Storm-Ready Baseline (`features.py`):** Pre-disaster healthy field photos triggered by 3-day forecast rainfall alerts (`>= 35.0 mm` default), linkable directly to a future claim.
- **Damage Progression Follow-ups (`features.py`):** Farmers can upload follow-up photos over time to compare AI-checked `affected_percent` progression.
- **Village Cluster Alerts (`alerts.py`):** Auto-flags localized disaster clusters (`>= 3` claims within `3` days in the same village) on the officer dashboard and field map.
- **Officer AI Override:** Officers can override the AI label with a mandatory reason while keeping the original CLIP prediction permanently visible.
- **Locked Final Decisions &amp; One-Time Appeals:** Final insurer/senior decisions set `final_decision_locked = 1` (preventing edits); farmers may appeal a rejection once with a reason and optional new evidence.
- **In-App Notifications &amp; Audit Trail:** Every stage change writes to `stage_history`, `claim_events`, `audit_log`, and `notifications`.
- **Tamper-Evident PDF + QR Report (`evidence.py`):** Downloadable claim dossier for farmers, officers, and insurers.
- **Built-In 50-Claim Evaluation &amp; Stress Test (`eval_page.py`):** Displays tuning vs held-out metrics, confusion matrices, per-manipulation recall, and an unseen stress test.

---

## 5. Five User Roles

| Role | Demo Account Phone | Portal Sections | Core Responsibilities |
| --- | --- | --- | --- |
| **Farmer** | `9000000001` | Overview, Submit Claim, My Claims, Storm-Ready Baseline, Bank Details (Sim), Recovery Advisor | Submit guided 5-photo claims, track timelines, re-upload requested evidence, appeal once, save masked bank details, confirm simulated payouts |
| **Agriculture Officer** | `9000000002` | Verification Queue, Field Map &amp; Clusters, Analytics, 50-Claim Evaluation | Triage duplicate-first queue, inspect EXIF/weather/AI evidence, record Drought/Flood weather-flag reviews, override AI with reason, request more photos, forward or reject |
| **Insurer** | `9000000003` | Verified Claims, Simulated Payouts, Decision Ledger, Hash Verification | Review officer-verified claims, approve/reject/request info, auto-escalate high values, run simulated payout desk, verify SHA-256 hashes &amp; download PDFs |
| **Senior Approver** | `9000000004` | Escalations, Appeals, Pending Monitor | Decide high-value claims (`>= ₹50,000` default) and disputed farmer appeals (reconsider or uphold), monitor overdue claims |
| **System Admin** | `9000000005` | Users &amp; Roles, System Config, Audit Log, TNAU Advisories, 50-Claim Evaluation | Manage user activation and roles, edit audited `system_config` rules, filter audit logs, manage verified `tnau_advisories` entries |

> **Demo Credentials Note:** Default demo passwords are configured in `seed_users.py` **for local demo only** and are **never hardcoded for production**. Override them securely via `HARVESTPROOF_FARMER_PASSWORD`, `HARVESTPROOF_OFFICER_PASSWORD`, `HARVESTPROOF_INSURER_PASSWORD`, `HARVESTPROOF_SENIOR_PASSWORD`, and `HARVESTPROOF_ADMIN_PASSWORD` environment variables or Streamlit Secrets.

---

## 6. System Architecture

```mermaid
flowchart LR
    F["Farmer Portal<br/>(5 Guided Photos + EXIF + Date + Location)"] --> EC["Evidence Coach<br/>(quality.py)"]
    EC --> AI["CLIP Zero-Shot Analysis<br/>(ai_model.py)"]
    EC --> REG["HSV Region Indicator<br/>(region.py)"]
    EC --> DUP["Multi-Signal Duplicate Check<br/>(duplicates.py)"]
    EC --> WX["Open-Meteo Rainfall Check<br/>(weather.py / alerts.py)"]

    AI --> SC["Explainable Evidence Score<br/>(0-100 + Trust Band Cap)"]
    REG --> SC
    DUP --> SC
    WX --> SC

    SC --> HASH["v2 SHA-256 Snapshot Hash<br/>+ Workflow Audit Chain<br/>+ QR &amp; PDF (evidence.py)"]
    HASH --> DB[("SQLite Database<br/>15 Tables (database.py)")]

    DB --> O["Officer Verification<br/>(Triage, Weather Flag, Override)"]
    O -->|"Needs More Evidence"| F
    O -->|"Forwarded / Verified"| I["Insurer Decision Desk<br/>(Locked Final Decision)"]
    I -->|"Amount >= Threshold<br/>or Appealed"| S["Senior Approver<br/>(Escalations &amp; Appeals)"]
    I -->|"Approved"| P["Simulated Payout Desk<br/>(Masked XXXXXX1234)"]
    S -->|"Approved"| P
    P -->|"Confirm Receipt"| F
    A["System Admin<br/>(Users, Config, Audit, TNAU)"] --> DB
```

---

## 7. Technology Stack

Pinned versions verified on **Python 3.13.5** (`requirements.txt` &amp; `packages.txt`):

| Layer | Technology | Pinned Version / Config | Purpose |
| --- | --- | --- | --- |
| **Web UI** | Streamlit | `1.68.0` | Multi-role interactive web portal (`app.py`) |
| **AI / Vision** | PyTorch (CPU) + Transformers | `torch==2.15.0`, `transformers==5.27.1` | Zero-shot `openai/clip-vit-base-patch32` classification &amp; embeddings |
| **Duplicate Detection** | OpenCV + ImageHash + PyWavelets | `opencv-python-headless==5.1.0.95`, `ImageHash==5.0.3`, `PyWavelets==1.10.0` | `dhash`, mirror `dhash`, ORB + RANSAC homography |
| **Image &amp; Data** | Pillow + NumPy + pandas + scikit-learn + joblib | `pillow==13.0.0`, `numpy==2.5.5`, `pandas==3.1.2`, `scikit-learn==1.10.0`, `joblib==1.6.0` | Decoding, EXIF parsing, HSV region masks, tables, evaluation |
| **Weather &amp; Geocoding** | Open-Meteo API + requests | `requests==2.34.2` | Historical/recent rainfall cross-check, 3-day storm alerts, village lookup |
| **Evidence Output** | ReportLab + qrcode | `reportlab==5.1.3`, `qrcode[pil]==8.3.1` | Tamper-evident PDF dossiers &amp; QR codes |
| **Storage** | SQLite | Built-in (`sqlite3`) | 15 relational tables with foreign keys and safe additive migrations |
| **System Packages** | Debian APT (`packages.txt`) | `libglib2.0-0`, `libgomp1` | Runtime libs for OpenCV &amp; PyTorch CPU |
| **Container Fallback** | Docker (`Dockerfile`) | `python:3.13-slim`, port `7860` | Hugging Face Spaces deployment (16 GB RAM CPU Basic) |

---

## 8. AI/ML Implementation Using CLIP

Implemented in `ai_model.py` using **`openai/clip-vit-base-patch32`** loaded once into a shared module-level cache (`_MODEL_CACHE`):

- **Classes evaluated:** `healthy`, `flood`, `drought`, `pest`.
- **Prompt ensembling:** **5 descriptive text prompts per class** (20 prompts total), averaged into normalized class text embeddings (not tuned on the test dataset).
- **Confidence threshold:** `LOW_CONFIDENCE_THRESHOLD = 0.45` — predictions below 45% are surfaced carefully so officers rely on visual inspection.
- **HSV Affected-Area Indicator (`region.py`):** Applies top-down sky removal (`_compute_sky_mask`) and computes green vs non-green crop share:
  - `Mostly healthy`: `< 45.0%` affected
  - `Mixed`: `45.0% – 69.9%` affected
  - `Mostly affected`: `>= 70.0%` affected
  - *Known limits:* ripe golden paddy, heavy shadows, and muddy water can look like affected area; this is an indicator only, **not** damage severity, acreage, or yield.

> **Important:** CLIP provides **image-based classification signals only**. It is **not final proof** of crop loss, cause, or fraud. Officers can always inspect raw photos and record an AI override with a mandatory reason.

---

## 9. Image Duplicate Detection

Implemented in `duplicates.py`. Every uploaded photo is compared strictly against **EARLIER claims only** using four combined signals, producing human-readable reason strings showing which check(s) fired and exact values:

| Signal | Threshold (tuning split only) | What It Catches |
| --- | --- | --- |
| **Perceptual `dhash`** | Hamming distance `<= 5` | Exact and near-identical reused images |
| **Mirror-aware `dhash`** | Hamming distance `<= 5` | Horizontally flipped copies |
| **ORB + Lowe Ratio + RANSAC** | `ratio = 0.75`, `reproj = 5.0 px`, `inliers >= 50` | Crops, resizes, rotations, borders, overlays |
| **CLIP Cosine Similarity** | Cosine `>= 0.99` | Near-identical semantic image embeddings |

### Reported Evaluation Results (Our Own Small Sets)

> **Honest Disclosure:** These results come from **our own small self-built test sets** (`25` genuine photos + scripted manipulated variants), **not** an independent field-trial benchmark. Never read `100%` on scripted edits as production accuracy.

**Held-Out Test Split** (`n = 20`: 10 genuine, 10 manipulated, `seed = 42`; thresholds selected on the `n = 30` tuning split only):

| Metric | Before (`dhash <= 5` only) | After (Multi-Signal) |
| --- | ---: | ---: |
| **Accuracy** | 65.0% | 100.0% |
| **Precision** | 100.0% | 100.0% |
| **Recall** | 30.0% | 100.0% |
| **F1 Score** | 46.2% | 100.0% |
| **Confusion Matrix** | `TP=3, FN=7, FP=0, TN=10` | `TP=10, FN=0, FP=0, TN=10` |

**Unseen Stress Test** (`stress_test_duplicates.py` — **not** used for tuning, `18` edits across `6` types + `25` genuine photos):
- Genuine false positives: **`0/25` (`0.0%`)**
- Overall stress recall: **`18/18` (`100.0%`)** (`low_jpeg`, `rotate_90`, `heavy_color`, `text_overlay`, `combo_crop_flip_bright`, `screen_photo_border`: `3/3` each)
- Observation: **`ORB+RANSAC`** caught all 18 stress edits; `CLIP cosine >= 0.99` alone fired on `0/18`.

---

## 10. SHA-256 Evidence Verification

Implemented in `evidence.py` using the **v2 two-layer integrity design**:

1. **Evidence Snapshot Hash (`reports.report_hash`)**
   - SHA-256 digest of **immutable submission evidence only**: core claim fields (`crop`, `claimed_damage`, `area_acres`, coordinates, `village`, `description`, `event_date`, `created_at`, AI outputs, `affected_percent`, weather check, `report_status`, `evidence_score`) plus every photo's metadata and raw file SHA-256 digest.
   - Normal post-submission workflow actions (officer review, weather-flag review, bank update, payout steps) do **not** invalidate this hash or cause a false **`Changed`** alert.
2. **Workflow Audit Trail Hash Chain (`workflow_chain_hash`)**
   - Separate chronological SHA-256 hash chain computed across `claim_events` rows to keep post-submission history tamper-evident.
3. **PDF Dossier &amp; QR Code**
   - `generate_claim_pdf_bytes()` renders a ReportLab PDF containing claim details, photos, AI outputs, evidence score breakdown, weather &amp; duplicate results, healthy share, vertical stage timeline, payout status, report hash, and QR code encoding claim ID + report hash.

> **Tamper-Evidence Limit:** SHA-256 detects accidental or partial modification of core fields or photo files. It cannot stop an attacker who has full local root write access to both the SQLite database and stored hashes.

---

## 11. Open-Meteo Weather Integration

Implemented in `weather.py` and `alerts.py` using free, keyless **Open-Meteo** APIs (`Weather data by Open-Meteo.com`):

- **Archive &amp; Forecast Selection:** Uses `/v1/forecast` (`past_days`) when the event is within `5` days of today (IST), and `/v1/archive` for older dates.
- **Starting Thresholds** *(explicit design defaults, not calibrated on local claim outcomes)*:
  - **Flood:** `7-day` rainfall `>= 50.0 mm` → `Supported`; `< 50.0 mm` → `Contradicted`
  - **Drought:** `30-day` rainfall `<= 25.0 mm` → `Supported`; `> 25.0 mm` → `Contradicted`
  - **Pest:** `Not applicable`
  - **Network / future date / invalid coords:** `Unavailable` (graceful fallback)
- **Storm Forecast Alerts:** 3-day peak forecast rainfall compared against configurable `storm_alert_rain_mm` (`35.0 mm` default).
- **Village Geocoding:** Open-Meteo Geocoding API (`countryCode=IN`) resolves village names to latitude/longitude with manual offline fallback.

> **Supporting Signal Only:** Open-Meteo provides **gridded** weather estimates, not field-level rain gauges. It is **never final proof** and never automatically rejects a claim.

---

## 12. Drought and Flood Review Signals

When Open-Meteo reports `Contradicted`:
1. The claim's **Trust Band is capped at `Medium`** everywhere (`claims_db.py`, officer queue/filter/analytics, insurer, senior approver, and PDF report) so no contradicted claim displays a green `High` trust indicator.
2. **Weather mismatch never auto-rejects.** Officers see a **damage-specific** `Weather Flag - Officer Review` panel (`_get_weather_flag_copy` in `officer.py`) displaying the recorded `weather_note`:
   - **Drought claims:** Explains that **30-day rainfall looks higher than the drought threshold**, notes earlier dry spells, irrigation failure, post-damage rain, gridded weather mismatch, or coordinate issues, and provides a drought-specific *Verified* option (never showing Flood/dam-release text).
   - **Flood claims:** Explains that **7-day rainfall looks low**, notes dam release or river overflow with little local rain or coordinate issues, and provides a flood-specific *Verified* option.
3. Officer choices (**Field visit needed**, **Ask farmer to explain** → moves claim to `NEEDS MORE EVIDENCE`, or **Verified: weather explained**) require a mandatory reason logged to `claim_events` and `audit_log`.

---

## 13. Evidence Scoring

Implemented in `scoring.py` (clamped `0–100` integer with transparent point-by-point breakdown; weights are explicit design choices, **not** empirically fitted fraud probabilities):

| Component | Points / Cap | Rule |
| --- | :---: | --- |
| Photos match claimed damage | `+30` max | `30 × (matching_photos / 5)` |
| Photos agree with each other | `+30` max | `30 × (majority_label_count / 5)` |
| Mean AI confidence | `+25` max | `25 × mean_CLIP_confidence` |
| All 5 guided photos checked | `+15` | `+15` all 5 AI-checked; `+5` all 5 uploaded (partial AI); `0` otherwise |
| Duplicate photo penalty | `-45` max | `-15` per duplicate/reused photo flagged |
| Weather contradiction penalty | `-20` | Applied only when Open-Meteo status is `Contradicted` |
| Late report penalty | `-10` | Applied when submitted after the 72-hour reporting window |

**Trust Bands (`classify_trust_band`):**
- **`High`:** `75 – 100` *(automatically capped at **`Medium`** when `weather_status == "Contradicted"`)*
- **`Medium`:** `50 – 74` *(or `>= 75` capped due to weather contradiction)*
- **`Low`:** `0 – 49`

---

## 14. Claim Verification Workflow

```mermaid
stateDiagram-v2
    [*] --> Submitted
    Submitted --> AI_Checked: CLIP + Region + Dup + Weather + Score
    AI_Checked --> OFFICER_REVIEW: Start Officer Review
    OFFICER_REVIEW --> NEEDS_MORE_EVIDENCE: Request More Evidence (mandatory reason)
    NEEDS_MORE_EVIDENCE --> OFFICER_REVIEW: Farmer Re-uploads (round_number + 1)
    OFFICER_REVIEW --> Officer_Rejected: Reject (reason)
    OFFICER_REVIEW --> Officer_Verified: Forward to Insurer

    Officer_Verified --> Insurer_Accepted: Accept (amount < threshold)
    Officer_Verified --> ESCALATED_TO_SENIOR: Amount >= ₹50,000 or Manual Escalate
    Officer_Verified --> Insurer_Rejected: Reject (final_decision_locked = 1)
    Officer_Verified --> Insurer_Need_More_Info: Request Info

    ESCALATED_TO_SENIOR --> Insurer_Accepted: Senior Approve
    ESCALATED_TO_SENIOR --> RETURNED_FOR_REVIEW: Return for Review
    ESCALATED_TO_SENIOR --> Insurer_Rejected: Senior Reject

    Officer_Rejected --> APPEAL_REQUESTED: Farmer One-Time Appeal
    Insurer_Rejected --> APPEAL_REQUESTED: Farmer One-Time Appeal
    APPEAL_REQUESTED --> APPEAL_RECONSIDERED: Senior Reconsiders
    APPEAL_REQUESTED --> APPEAL_UPHELD: Senior Upholds Rejection

    Insurer_Accepted --> AMOUNT_ENTERED: Enter Approved Amount
    AMOUNT_ENTERED --> PAYMENT_INITIATED: Initiate Simulated Payout
    PAYMENT_INITIATED --> PAID: Mark Paid (Simulated Txn Ref)
    PAYMENT_INITIATED --> PAYMENT_FAILED: Simulate Failure (Reason)
    PAYMENT_FAILED --> PAYMENT_INITIATED: Farmer Fixes Bank Details & Retry
    PAID --> CLOSED: Farmer Confirms Receipt
```

---

## 15. Recovery vs Replanting Advisor

- Displays **only** verified records stored in the `tnau_advisories` database table — HarvestProof **never generates invented agricultural advice**.
- Simple two-step farmer interface: **Step 1 (*What happened?*)** → **Step 2 (*Which stage is your crop?*)** with short bullet points, expandable source citation/date, and a *Words explained* glossary.
- Seeded idempotently with **12 non-pesticide paddy entries**:
  - **6 Thanjavur entries** (`seed_tnau_entries.py` — `TN9-Thanjavur 3.2.2011.pdf`)
  - **6 Thiruvarur entries** (`seed_tnau_tiruvarur.py` — `TN14-Thiruvarur 3.2.2011.pdf`)
- All pesticide/chemical spray lines are intentionally excluded. Every entry carries the reminder: *"Source is a 2011 plan. Confirm current recommendations with your local agriculture officer."*
- If no matching entry exists, the app displays a notice directing the farmer to their local agriculture officer. Admins can add, edit, and delete verified entries with mandatory citation and date.

---

## 16. Database Structure

SQLite (`harvestproof.db`) initialized via safe additive migrations in `database.py` with **15 tables**:

| Table | Purpose |
| --- | --- |
| `users` | Accounts across all 5 roles (`farmer`, `officer`, `insurer`, `senior_approver`, `admin`) with PBKDF2 password hashes |
| `claims` | Core claim metadata, AI outputs, weather results, scores, overrides, escalation fields, `final_decision_locked` |
| `photos` | Guided damage, baseline, and extra re-uploaded photos (`dhash`, `sha256_hash`, EXIF `quality_note`, `round_number`) |
| `claim_events` | Chronological event log used for display and the separate `workflow_chain_hash` |
| `reports` | Sealed v2 SHA-256 `report_hash`, issuer, timestamp |
| `stage_history` | Formal stage-to-stage transition records with actor and reason |
| `audit_log` | System-wide audit trail across users, config, claims, weather flags, and payouts |
| `system_config` | Admin-editable rules: `escalation_amount_threshold` (`50000`), `pending_alert_hours` (`48`), `escalate_disputed_claims` (`true`), `storm_alert_rain_mm` (`35.0`) |
| `notifications` | In-app unread/read alerts routed to farmers and next-stage reviewers |
| `farmer_bank_profiles` | Masked bank metadata (`account_holder`, `bank_name`, `ifsc`, `last_four_digits` only) |
| `payouts` | Simulated payout lifecycle, transaction ref, failure reason, confirmation timestamps |
| `appeals` | One-time farmer appeals preserving original rejection reasons |
| `baselines` | Pre-disaster Storm-Ready Baseline photo records linkable to claims |
| `followups` | Post-submission follow-up photos and `affected_percent` progression |
| `tnau_advisories` | Verified district/crop/damage/stage recovery &amp; replanting entries with source citations |

---

## 17. Installation Instructions

Windows 10/11 (PowerShell):

```powershell
# 1. Clone the repository
git clone https://github.com/DHARANI200608/harvestproof.git
cd harvestproof

# 2. Create and activate a Python 3.13 virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# 3. Install pinned dependencies (uses CPU-only PyTorch wheel)
python -m pip install --upgrade pip
pip install -r requirements.txt
```

> Optional: Before running in any shared environment, set password overrides via environment variables (`HARVESTPROOF_FARMER_PASSWORD`, `HARVESTPROOF_OFFICER_PASSWORD`, `HARVESTPROOF_INSURER_PASSWORD`, `HARVESTPROOF_SENIOR_PASSWORD`, `HARVESTPROOF_ADMIN_PASSWORD`).

---

## 18. Local Execution & Testing

Start the Streamlit portal:

```powershell
.\venv\Scripts\streamlit.exe run app.py
```

On first launch with an empty database, `ensure_bootstrap_data()` in `app.py` automatically creates all 15 tables, seeds the 5 role accounts, and loads the 12 Thanjavur &amp; Thiruvarur TNAU 2011 paddy entries (idempotent — existing records are never overwritten).

*(Optional: run `python seed_demo_data.py` to populate 8 `[DEMO STAGE]` claims covering workflow stages.)*

Run automated verification suites (all workflow/feature/evidence tests run on isolated temporary databases and never modify `harvestproof.db`):

```powershell
python test_workflow.py
python test_evidence.py
python test_scoring.py
python test_features.py
python eval_50_claims.py
python stress_test_duplicates.py
```

See [DEMO_SCRIPT.md](DEMO_SCRIPT.md) for a step-by-step live walkthrough and [DEPLOY.md](DEPLOY.md) for deployment checklists.

---

## 19. Live Deployment

- **Live URL (Streamlit Community Cloud):** [https://harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app/](https://harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app/)
- **Branch / Entry point:** `main` / `app.py`
- **System dependencies:** `packages.txt` (`libglib2.0-0`, `libgomp1`) and `requirements.txt` (`--extra-index-url https://download.pytorch.org/whl/cpu`)
- **Secrets management:** Set `HARVESTPROOF_*_PASSWORD` overrides in Streamlit Community Cloud **Settings → Secrets** (never commit `.env` or `.streamlit/secrets.toml`).
- **Cloud hosting note:** Streamlit Community Cloud free tier provides ~1 GB RAM, which can be tight when PyTorch + `openai/clip-vit-base-patch32` (~605 MB weights) + OpenCV load together. A ready-to-use [Dockerfile](Dockerfile) (CPU-only PyTorch, port `7860`, non-root UID `1000`) is included for **Hugging Face Spaces (CPU Basic — 16 GB RAM)** if higher RAM headroom is needed. SQLite (`harvestproof.db`) and `uploads/` reset on container restarts in stateless cloud hosting.

---

## 20. Limitations

1. **Simulated payouts only:** No real bank, NPCI, or DBT transfer occurs; only the last 4 digits of bank accounts are saved.
2. **AI output is not final proof:** Zero-shot CLIP signals and HSV healthy-share indicators can be affected by lighting, shadows, golden ripe paddy, or muddy water.
3. **Small self-built evaluation sets:** Held-out (`n = 20`) and stress-test (`n = 18`) duplicate-detection metrics come from scripted manipulations of 25 genuine photos — not an independent multi-region field benchmark.
4. **Upload mode limits:** `CAPTURE_MODE = "upload"` cannot cryptographically prove when or where a photo was captured (EXIF can be stripped by messaging apps or edited). Camera-only mode (`CAPTURE_MODE = "camera"`) is implemented but disabled by default for laptop demos.
5. **Gridded weather data:** Open-Meteo rainfall can disagree with localized dam releases or river overflow; mismatches never auto-reject claims.
6. **Uncalibrated thresholds:** Flood (`50 mm / 7 days`), Drought (`25 mm / 30 days`), storm alerts (`35 mm`), and score point weights are explicit starting design choices.
7. **2011 district advisory scope:** Seeded TNAU entries cover Thanjavur and Thiruvarur paddy plans from 2011 only (pesticide lines excluded).
8. **Single crop evaluated:** Only paddy (`healthy`, `flood`, `drought`) has been evaluated; Banana, Sugarcane, Cotton, Maize, and Pest remain future work.
9. **Local SQLite tamper-evidence limit:** SHA-256 detects partial/accidental edits, not an attacker with full write access to both records and stored hashes.

---

## 21. Future Enhancements

- Enable live camera-only capture (`CAPTURE_MODE = "camera"`) with hardware-attested GNSS location and capture timestamps on mobile devices.
- Expand real-world field evaluation datasets across **Banana, Sugarcane, Cotton, Maize, and Pest** damage classes.
- Integrate newer official TNAU/government contingency advisories across more Tamil Nadu districts (including Karur).
- Move storage from local SQLite + filesystem to managed **PostgreSQL** and **object storage (S3/GCS)** for durable multi-user production deployments.
- Complete full Tamil-script (`ta`) translations across all sub-pages and role dashboards.
- Replace simulated payout states with an authorized **DBT / banking API** integration after institutional approval.

---

## 22. Screenshots

### Project Banner

![HarvestProof Banner](assets/harvestproof-banner.png)

### Application Screenshots Gallery

To keep documentation honest and protect privacy, **only real, redacted screenshots from the running app** (never fabricated mockups and never showing passwords, private farmer data, or live database credentials) belong in `assets/screenshots/`.

| Screen | Planned File Path | Status |
| --- | --- | --- |
| Login Page | `assets/screenshots/01-login.png` | Ready to add |
| Farmer Dashboard | `assets/screenshots/02-farmer-dashboard.png` | Ready to add |
| Claim Submission | `assets/screenshots/03-claim-submission.png` | Ready to add |
| Evidence Assessment | `assets/screenshots/04-evidence-assessment.png` | Ready to add |
| Officer Dashboard | `assets/screenshots/05-officer-dashboard.png` | Ready to add |
| Insurer Dashboard | `assets/screenshots/06-insurer-dashboard.png` | Ready to add |
| Senior Approver Dashboard | `assets/screenshots/07-senior-approver-dashboard.png` | Ready to add |
| Admin Dashboard | `assets/screenshots/08-admin-dashboard.png` | Ready to add |

*(Once captured into `assets/screenshots/`, each image can be embedded directly in this gallery.)*

---

## 23. Developer Information

| Field | Details |
| --- | --- |
| **Developer** | **Dharani K** |
| **Degree** | B.E. Artificial Intelligence and Machine Learning |
| **College** | V.S.B. Engineering College |
| **GitHub** | [github.com/DHARANI200608](https://github.com/DHARANI200608) |
| **LinkedIn** | [linkedin.com/in/dharani-k-29196236a](https://www.linkedin.com/in/dharani-k-29196236a/) |
| **Live Demo** | [harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app](https://harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app/) |

---

<p align="center">
  <em>Built with care for transparent, accountable, and farmer-friendly crop damage verification.</em><br/>
  <sub>Weather data by <a href="https://open-meteo.com/">Open-Meteo.com</a> &bull; Recovery advisories sourced from TNAU / ICAR-CRIDA District Contingency Plans (2011)</sub>
</p>
