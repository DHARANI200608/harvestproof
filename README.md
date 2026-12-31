<p align="center">
  <img src="assets/harvestproof-banner.png" alt="HarvestProof Banner" width="100%" />
</p>

<h1 align="center">HarvestProof</h1>
<p align="center"><strong>AI-Powered Crop Damage Assessment & Evidence Verification System</strong></p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-2E6F40?style=flat-square&logo=python&logoColor=white" alt="Python" />
  <img src="https://img.shields.io/badge/Streamlit-1.68-1F4D3A?style=flat-square&logo=streamlit&logoColor=white" alt="Streamlit" />
  <img src="https://img.shields.io/badge/PyTorch-CPU-3F7D4E?style=flat-square&logo=pytorch&logoColor=white" alt="PyTorch" />
  <img src="https://img.shields.io/badge/CLIP-ViT--B%2F32-4B8B5C?style=flat-square" alt="CLIP" />
  <img src="https://img.shields.io/badge/SQLite-Database-1F4D3A?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
</p>

---

## Problem Statement

Farmers in Tamil Nadu frequently lose crops to flood, drought, and pest outbreaks, yet crop insurance claims are slow, disputed, and hard to verify:

- Farmers do not know what photo angles, quality, or dates reviewers need.
- Officers have to check large claim queues manually for reused or manipulated photos.
- Claims can stall silently without status updates, clear rejection reasons, or payout tracking.

---

## Proposed Solution

**HarvestProof** provides a transparent, tamper-evident claim verification workflow connecting **Farmers, Agriculture Officers, Insurers, Senior Approvers, and System Admins**:

- Guides farmers to upload **5 standardized field photos** with real-time quality checks and EXIF flags.
- Produces **explainable AI, duplicate, and weather risk signals** (never auto-rejecting claims).
- Tracks every stage with mandatory reasons, escalation rules, one-time appeals, **SHA-256 evidence hashes**, downloadable **PDF + QR reports**, and **simulated payout tracking**.

> **Honest Boundary:** AI, weather, and duplicate checks are **risk signals only** — human officers and insurers make all final decisions. Payouts are **simulated** (masked `XXXXXX1234`, last 4 digits only).

---

## System Architecture

```mermaid
flowchart LR
    F["Farmer<br/>(5 Photos + EXIF + Location)"] --> EC["Evidence Coach"]
    EC --> AI["CLIP Zero-Shot + HSV Region"]
    EC --> DUP["Multi-Signal Duplicate Check"]
    EC --> WX["Open-Meteo Weather Check"]

    AI --> SC["Evidence Score (0-100)<br/>+ Trust Band Cap"]
    DUP --> SC
    WX --> SC

    SC --> HASH["v2 SHA-256 Hash<br/>+ PDF & QR Report"]
    HASH --> DB[("SQLite (15 Tables)")]

    DB --> O["Officer Review<br/>(Weather Flag / AI Override)"]
    O -->|"Needs More Evidence"| F
    O -->|"Verified"| I["Insurer Decision<br/>(Locked Final)"]
    I -->|"High Value / Appeal"| S["Senior Approver"]
    I -->|"Approved"| P["Simulated Payout"]
    S -->|"Approved"| P
```

---

## Key Features

- **5-Angle Guided Capture:** `NE`, `NW`, `SE`, `SW`, and `Close-up` photos with Evidence Coach checks (resolution, brightness, blur, duplicate slots) and EXIF date/GPS review flags.
- **Zero-Shot CLIP + HSV Region Share:** Classifies `healthy`, `flood`, `drought`, and `pest` using `openai/clip-vit-base-patch32` and estimates non-green crop share after sky removal.
- **Multi-Signal Duplicate Detection:** Checks against *earlier* claims using `dhash`, mirror `dhash`, ORB + RANSAC homography, and CLIP cosine similarity.
- **Open-Meteo Weather Check:** Rainfall cross-check (Flood: `50 mm / 7d`, Drought: `25 mm / 30d`), village geocoding finder, and Flood/Drought-specific officer review (contradictions cap trust at `Medium` and never auto-reject).
- **Tamper-Evident Evidence:** v2 SHA-256 snapshot hash for core claim + photos, separate audit trail hash chain, QR code, and ReportLab PDF report.
- **Full Claim Lifecycle:** `Needs More Evidence` re-upload loop, AI override with reason, escalation (`>= ₹50,000`), one-time appeals, masked bank profiles, simulated payouts, Storm-Ready Baseline, and 2011 TNAU paddy advisories (Thanjavur & Thiruvarur).
- **Bilingual Support:** English and Tamil script toggle (`i18n.py`).

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Web App** | Streamlit `1.68.0` |
| **AI & Vision** | PyTorch `2.15.0` (CPU), Transformers `5.27.1` (CLIP `ViT-B/32`), OpenCV, ImageHash, Pillow |
| **Data & Weather** | SQLite (15 tables), NumPy, pandas, scikit-learn, Open-Meteo API |
| **Reports** | ReportLab PDF, `qrcode[pil]` |

---

## Run Locally (Windows PowerShell)

```powershell
git clone https://github.com/DHARANI200608/harvestproof.git
cd harvestproof
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

On first start with an empty database, `app.py` automatically creates all tables and seeds the 5 role accounts (`9000000001`–`9000000005`) and 12 TNAU 2011 paddy entries.

---

## Limitations

- **Simulated payouts:** No real bank or DBT transfer occurs.
- **Signals, not proof:** CLIP, HSV region share, and gridded weather data can disagree with real field conditions.
- **Small evaluation sets:** Duplicate metrics (`n=20` held-out, `n=18` stress test) come from our own scripted edits on 25 genuine photos.
- **Advisory & crop scope:** TNAU entries are from 2011 Thanjavur/Thiruvarur paddy plans only (confirm locally).

---

## Live Demo & Deployment

<p align="center">
  <a href="https://harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app/">
    <img src="https://img.shields.io/badge/Launch%20Live%20App-HarvestProof-1F4D3A?style=for-the-badge&logo=streamlit&logoColor=white" alt="Launch Live App" />
  </a>
</p>

- **Deployed URL:** https://harvestproof-2gyjyt3piyhvzqk2t5zr36.streamlit.app/
- **Hosting:** Streamlit Community Cloud (`main` branch, `app.py` entry point; `Dockerfile` also included for Hugging Face Spaces 16 GB RAM CPU Basic).

---

