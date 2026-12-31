# HarvestProof Deployment Checklist & Cloud Feasibility

## Cloud Feasibility Verdict (Streamlit Community Cloud Free Tier)

**Verdict: Likely to exceed or hit RAM limits on Streamlit Community Cloud free tier.**

- Installed stack footprint (Windows local venv):
  - `torch==2.15.0` (CPU wheel ~200+ MB installed, high runtime arena overhead)
  - `transformers==5.27.1`
  - `openai/clip-vit-base-patch32` model weights (~605 MB on disk; ~700 MB–1.2 GB resident RAM during inference alongside Streamlit, pandas, Pillow, and OpenCV)
- Streamlit Community Cloud free tier provides roughly **1 GB RAM** per app container. Loading PyTorch + CLIP + Streamlit + OpenCV concurrently risks **OOM crashes / restarts** on cold start or simultaneous claims.

### Recommended Fallbacks
1. **Local Laptop Demo (Primary Recommendation for Viva / Jury)**
   - Runs reliably on Windows 10/11 with `venv` and cached Hugging Face weights (`HF_HUB_OFFLINE=1` works fully offline after first download).
   - Zero cold-start OOM risk and persistent local `harvestproof.db` + `uploads/`.
2. **Hugging Face Spaces (Docker or Streamlit SDK, CPU Basic — 16 GB RAM)**
   - Much higher RAM headroom (16 GB vs ~1 GB), ideal for hosting PyTorch + `openai/clip-vit-base-patch32` reliably.
   - Note: ephemeral disk still resets unless persistent storage is enabled.

---

## Pre-Deployment Checklist

- [ ] **Pinned dependencies:** `requirements.txt` includes pinned `streamlit`, `torch`, `transformers`, `opencv-python-headless`, `ImageHash`, `reportlab`, `qrcode[pil]`, `requests`, `PyWavelets`.
- [ ] **Secrets & env vars (never commit `.env` or `.streamlit/secrets.toml`):**
  Configure strong overrides before any shared/public launch:
  ```toml
  # .streamlit/secrets.toml or platform environment variables
  HARVESTPROOF_FARMER_PASSWORD = "<strong-password>"
  HARVESTPROOF_OFFICER_PASSWORD = "<strong-password>"
  HARVESTPROOF_INSURER_PASSWORD = "<strong-password>"
  HARVESTPROOF_SENIOR_PASSWORD = "<strong-password>"
  HARVESTPROOF_ADMIN_PASSWORD = "<strong-password>"
  ```
- [ ] **Auto-bootstrap on empty DB:** `app.py` calls `ensure_bootstrap_data()` on startup — automatically runs `init_db()`, seeds the 5 role accounts (if `users` is empty), and seeds Thanjavur + Thiruvarur TNAU entries (if `tnau_advisories` is empty). All seeders are idempotent and never overwrite existing records.
- [ ] **Ephemeral SQLite & uploads warning:** On Streamlit Community Cloud / stateless containers, **`harvestproof.db` and `uploads/` are wiped on reboot or redeploy**. For real production use, move storage to managed Postgres/Supabase and object storage (S3/GCS).
- [ ] **How to reseed after a wipe:**
  ```bash
  python seed_users.py
  python seed_tnau_entries.py
  python seed_tnau_tiruvarur.py
  # Optional demo claims (requires sample images in eval_data/genuine/ or skips photo attachment):
  python seed_demo_data.py
  ```
- [ ] **Git hygiene check:** Ensure `harvestproof.db`, `harvestproof_backup*.db`, `uploads/`, `eval_data/`, `*.pdf`, `.env`, and `.streamlit/secrets.toml` remain ignored by `.gitignore`.
