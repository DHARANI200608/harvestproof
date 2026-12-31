---
title: HarvestProof
emoji: 🌾
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
---

# HarvestProof

**An AI-Powered Crop Damage Assessment and Evidence Verification System**

HarvestProof helps Tamil Nadu farmers, agriculture officers, insurers, and senior approvers document and verify crop damage claims (flood, drought, pest) with a tamper-evident evidence trail, transparent AI risk signals, a claim workflow that never silently stalls, and a **simulated** payout tracker.

> **Honest Boundary:** Payout tracking in HarvestProof is **SIMULATED** (`Simulated - a real deployment would connect to a bank / DBT API`). No real money moves, and **only the last 4 digits** of a bank account number are stored (masked as `XXXXXX1234`). Automated AI, weather, and duplicate signals are **decision-support only** — human officers and insurers always decide.

---

## Key Features
1. **Upload Mode Default (`CAPTURE_MODE = "upload"` in `farmer.py`)** — Live camera-only mode (`CAPTURE_MODE = "camera"`) is implemented in the codebase and kept ready as a future feature (`TEST_MODE` alias preserved). Uploaders accept `jpg`, `jpeg`, `png`, and `webp`.
2. **EXIF Date & GPS Review Flags** — On uploaded photos, original bytes are checked for EXIF capture date and GPS presence, stored in `photos.quality_note`, and shown to officers. **Missing EXIF is only a flag for officer review, never an automatic rejection** (WhatsApp, screenshots, and some phone apps strip EXIF).
3. **Village Location Finder (Open-Meteo Geocoding)** — Both **Submit Claim** and **Storm-Ready Baseline** include a one-click village → latitude/longitude lookup with graceful offline fallback to manual entry and a Google Maps check link.
4. **Weather Check & Officer Weather-Flag Review (No Auto-Reject)** — If Open-Meteo rainfall contradicts a claim (`Contradicted`), the trust band is **capped at `Medium`** everywhere (officer queue, filter, analytics, insurer, senior approver, and PDF). Weather mismatch **never auto-rejects**; officers record **Field visit needed**, **Ask farmer to explain** (moves to `NEEDS MORE EVIDENCE`), or **Verified: weather explained** with a mandatory reason logged to `claim_events` and `audit_log`.
5. **Simplified Recovery Advisor (`tnau_advisories`)** — Step 1 (*What happened?*) + Step 2 (*Crop stage*) with short bullets, expandable source citation, and a *Words explained* glossary. Seeded idempotently with **6 Thanjavur** (`TN9-Thanjavur 3.2.2011.pdf`) and **6 Thiruvarur** (`TN14-Thiruvarur 3.2.2011.pdf`) paddy entries — all pesticide/chemical sprays intentionally excluded.
6. **Multi-Signal Reused/Manipulated Photo Detection (`duplicates.py`)** — Combines `dhash`, mirror-aware `dhash`, ORB + Lowe ratio + RANSAC homography, and CLIP cosine similarity strictly against **earlier** claims, displaying exact reason strings in the officer view.
7. **Tamper-Evident Evidence Hash (v2) + Audit Chain (`evidence.py`)** — See design below. Generates ReportLab PDF dossiers (without the Linear Probe row) and QR codes.
8. **Claim Workflow, Escalation, Appeals & Simulated Payouts** — 5 roles (`farmer`, `officer`, `insurer`, `senior_approver`, `admin`), `Pending too long` flags, one-time appeal, locked final decisions, masked bank profiles (`XXXXXX1234`), and simulated payout retry flow.

---

## Tamper-Evident Hash Design (v2)

Earlier versions included mutable `claims.status` and post-submission `claim_events` inside the sealed snapshot hash, which caused a **false `"Changed"` warning** after normal workflow updates (such as updating bank details on a failed payout).

**Current v2 design:**
- **Evidence Snapshot Hash (`reports.report_hash`)**: Covers **immutable submission evidence only** — core claim fields (crop, damage, area, location, description, event date, AI outputs, affected %, weather check, report status, evidence score) plus every damage/baseline photo's metadata and raw file SHA-256 bytes digest.
- **Workflow Audit Trail Hash Chain (`workflow_chain_hash`)**: Separate SHA-256 chain computed chronologically over `claim_events`.
- Result: editing any photo file or core claim field triggers **`Changed`**, while normal workflow events (officer review, bank update, payout steps, weather flag review) keep the evidence hash **`Genuine`**.

---

## Roles & Demo Accounts (`seed_users.py`)

> **DEMO ONLY:** Passwords are for local demo only (override via `HARVESTPROOF_*_PASSWORD` environment variables before any shared/deployed use).

| Role | Phone | Landing Portal |
|---|---|---|
| Farmer | `9000000001` | Overview, Submit Claim, My Claims, Storm-Ready Baseline, Bank Details (Sim), Recovery Advisor |
| Agriculture Officer | `9000000002` | Verification Queue, Field Map & Clusters, Analytics, 50-Claim Evaluation |
| PMFBY Insurer | `9000000003` | Verified Claims, Simulated Payouts, Decision Ledger, Hash Verification |
| Senior Approver | `9000000004` | Escalations, Appeals, Pending Monitor |
| System Admin | `9000000005` | Users & Roles, System Config, Audit Log, TNAU Advisories, 50-Claim Evaluation |

---

## Duplicate Detection Evaluation & Stress Test (Our Own Small Sets)

### Held-Out Test Split (`n=20`: 10 genuine, 10 manipulated, `seed=42`)
Frozen thresholds chosen on the **tuning split only** (`n=30`): `dhash <= 5`, `mirror_dhash <= 5`, `orb_inliers >= 50`, `clip_cosine >= 0.99`.

| Metric | Before (`dhash <= 5`) | After (Multi-Signal) |
|---|---:|---:|
| Accuracy | 65.0% | 100.0% |
| Precision | 100.0% | 100.0% |
| Recall | 30.0% | 100.0% |
| F1 Score | 46.2% | 100.0% |
| Confusion Matrix | `TP=3, FN=7, FP=0, TN=10` | `TP=10, FN=0, FP=0, TN=10` |

### Stress Test (`eval_data/stress_results.json` — NOT used for tuning, our own small set)
Run with the exact same **frozen thresholds** on 6 unseen manipulation types (`3` each = `18` stress images, `25` genuine photos):
- Genuine false positives: **`0/25` (`0.0%`)**
- Overall stress recall: **`18/18` (`100.0%`)** — `low_jpeg: 3/3`, `rotate_90: 3/3`, `heavy_color: 3/3`, `text_overlay: 3/3`, `combo_crop_flip_bright: 3/3`, `screen_photo_border: 3/3`
- Note: **`ORB+RANSAC`** caught all 18 stress edits (CLIP cosine alone at `>= 0.99` did not fire on any of the 18). Real-world photos taken separately by different cameras/angles in adjacent fields can behave very differently.

---

## How to Run (Windows 10/11 PowerShell)

```powershell
cd C:\Users\dhara\Downloads\HarvestProof
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```
*(On first start with an empty DB, `app.py` automatically creates tables and seeds the 5 demo accounts + Thanjavur and Thiruvarur TNAU entries idempotently. Optionally run `python seed_demo_data.py` to add 8 `[DEMO STAGE]` claims.)*

### Run Automated Tests
```powershell
python test_evidence.py
python test_workflow.py
python test_scoring.py
python test_features.py
python eval_50_claims.py
python stress_test_duplicates.py
```

See [DEMO_SCRIPT.md](DEMO_SCRIPT.md) for the live demo script and [DEPLOY.md](DEPLOY.md) for deployment readiness & Streamlit Cloud feasibility notes.

---

## Known Limitations
1. **Payout is simulated**: No real bank, NPCI, or DBT API integration. Only masked last-4 account digits are stored.
2. **Evaluation sets are our own small sets**: The `100%` held-out result (`n=20`) and stress test (`n=18`) are on **scripted manipulations** derived from our own small collection of 25 genuine photos — not an independent field-trial benchmark.
3. **Upload mode cannot prove when or where a photo was taken**: Live camera-only capture (`CAPTURE_MODE = "camera"`) is implemented but disabled in this demo. Upload mode relies on EXIF, duplicate detection, and weather checks, which are weaker than live capture (EXIF can be edited or stripped).
4. **Weather check uses gridded forecast/archive data**: Open-Meteo rainfall can disagree with real local flooding such as dam release or river overflow; mismatches never auto-reject claims.
5. **TNAU entries come from 2011 district plans**: Thanjavur (`TN9-Thanjavur 3.2.2011.pdf`) and Thiruvarur (`TN14-Thiruvarur 3.2.2011.pdf`) paddy entries only; pesticide sprays are excluded. Always confirm current recommendations with a local agriculture officer.
6. **Demo passwords are for demo only**: Change or override via `HARVESTPROOF_*_PASSWORD` env variables before any shared/deployed use.
7. **Single crop evaluated**: Only paddy (`healthy`, `flood`, `drought`) has been evaluated; Banana, Sugarcane, Cotton, Maize, and Pest remain future work.
8. **Local SQLite tamper-evidence limit**: SHA-256 detects accidental or partial edits, not an attacker with full root write access to both records and stored hashes.

## Future Work
- Live camera-only capture (`CAPTURE_MODE = "camera"`) is implemented but disabled in this demo. Enable on mobile/kiosk deployments with camera access for stronger capture-time assurance.
- Add hardware-attested GNSS coordinates, external multi-crop field datasets (Banana, Sugarcane, Pest), managed Postgres/object storage, and official TNAU updated circulars.
