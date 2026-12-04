# HarvestProof

**An AI-powered crop damage evidence verification system for faster insurance and relief claims.**

HarvestProof helps farmers prove crop damage and helps officers verify it quickly. A farmer submits photos of the damaged field. The system checks the photos with AI, looks for reused photos, cross-checks the claim against real rainfall data, and combines the checks into one **Evidence Confidence Score (0 to 100)**. Officers review the least trustworthy claims first.

> HarvestProof supports claims with evidence. It does not process payments, and every final decision is taken by a human officer.

## The problem

- Crop damage claims (insurance or relief) usually need an official to visit the field, which takes weeks.
- By then the evidence may be gone, so honest claims get delayed or rejected for lack of proof.
- Fake or reused photos make verification harder.

## What it does

1. The farmer enters crop, damage type, location and damage date, and adds 5 photos of the field.
2. **AI damage check:** CLIP compares each photo with text descriptions (flood, drought, pest, healthy). Each photo gets its own result.
3. **Consistency check:** the claim is flagged if the photos disagree with each other or with the claimed damage.
4. **Duplicate photo detection:** each photo gets a perceptual-hash fingerprint, so reused, resized or brightened copies are found, even when shuffled between photo slots.
5. **Weather cross-check:** real rainfall at the field location is fetched and compared with the claim.
6. **Evidence Confidence Score:** the checks are combined into one explainable score with a breakdown and a trust level (High, Medium, Low).
7. **Officer dashboard:** claims are sorted so the doubtful ones come first. The officer sees photos, AI results, duplicate matches and the score, then approves, rejects or requests more photos. Every action is saved in an audit trail.

## Project status

| Module | Status |
|---|---|
| Role-based login (farmer, officer, insurer) | Done |
| Farmer claim submission with 5 guided photos | Done |
| AI damage assessment (per photo and per claim) | Done |
| Duplicate photo detection | Done |
| Evidence Confidence Score (version 2) | Done |
| Officer dashboard (list, filters, detail, decisions, audit trail, map, analytics) | Done |
| Weather cross-check (Open-Meteo) | Module tested, being connected to the claim flow |
| Insurer dashboard (claim decision) | Planned |
| Evidence report with QR code and verification page | Planned |
| Automatic GPS capture, Tamil interface | Planned |

## Tech stack

- **Frontend and app:** Python, Streamlit
- **AI:** PyTorch, Hugging Face Transformers (`openai/clip-vit-base-patch32`)
- **Image processing:** Pillow, NumPy
- **Database:** SQLite
- **Weather data:** Open-Meteo API (no API key needed)

## How the score works

| Check | Points |
|---|---|
| Photos match the claimed damage | 30 |
| Photos agree with each other | 30 |
| AI confidence | 25 |
| All 5 photos checked | 15 |
| Duplicate photo penalty | -15 per duplicate photo, up to -45 |

A score of 75 or more is High, 50 to 74 is Medium, and below 50 is Low. The score is a risk signal that helps officers decide where to look first. It is not a verdict.



## Project structure

```
app.py              login and role routing
database.py         database tables and queries
claims_db.py        queries used by the officer dashboard
farmer.py           farmer claim form and claim list
farmer_checks.py    AI, duplicate and weather result display
officer.py          officer dashboard
scoring.py          Evidence Confidence Score
duplicates.py       perceptual-hash duplicate detection
weather.py          rainfall check using Open-Meteo
ai_model.py         CLIP damage classification
severity.py         rough non-green-area indicator
seed_users.py       demo accounts
```

