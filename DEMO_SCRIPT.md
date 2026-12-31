# HarvestProof Live Demo Script (Upload Mode Default)

One action per line for a smooth viva / jury walkthrough.

1. Open PowerShell in `C:\Users\dhara\Downloads\HarvestProof` and activate the venv: `.\venv\Scripts\Activate.ps1`
2. Start the app: `streamlit run app.py`
3. Log in as **Farmer** (`9000000001` / demo password — local demo only, no trailing spaces).
4. Open **Bank Details (Sim)**, enter sample holder name, bank name, IFSC (`SBIN0001234`), and a dummy account number, then click **Save Masked Bank Details**.
5. Confirm only the **last 4 digits** (`XXXXXX...`) are displayed with the simulated-payout disclaimer banner.
6. Open **Submit Claim**, type a village (e.g., `Orathanadu`), and click **Find location from village** to auto-fill latitude/longitude via Open-Meteo geocoding (or enter manually if offline).
7. Select crop, damage type, area, and damage date; review the **Evidence Coach** checklist and upload-mode tip (*original photos taken on the damage date, not screenshots or forwarded images*).
8. Upload 5 guided field photos (`jpg`/`jpeg`/`png`/`webp`), point out the per-photo **EXIF date / GPS note** (missing EXIF is flagged for officer review, never auto-rejected).
9. Click **Claim submit seyyungal / Submit Claim** and wait for AI, region, weather, multi-signal duplicate, and SHA-256 checks.
10. Log out and log in as **Officer** (`9000000002` / demo password).
11. Open **Verification Queue**, check the **Trust** column (note `Medium (capped)` when weather is `Contradicted` even if score >= 75) and `Pending too long` on demo claim `#6`.
12. Select the newly submitted claim (or Claim `#13`) and review the **Weather Flag - Officer Review** box (no auto-reject; pick **Field visit needed** or **Verified: weather explained**, enter a mandatory reason, and save).
13. Enter a reason in **Decision / Request Reason** and click **Request More Evidence**.
14. Log out and log in as **Farmer**, open **My Claims**, read the officer's reason, upload Round 2 photo(s), and click **Send Round 2 Evidence**.
15. Log out and log in as **Officer**, verify the claim returned to `OFFICER REVIEW` with **Evidence Round 2** attached, then click **Forward to Insurer**.
16. Log out and log in as **Insurer** (`9000000003` / demo password).
17. Open **Verified Claims**, select the claim, enter `25000` (or `>= 50000` to auto-escalate to **Senior Approver** `9000000004`), and click **Accept Claim**.
18. Open **Simulated Payouts**, click **1. Save Approved Amount**, then **2. Initiate & Mark PAID (Sim)** (note the simulated disclaimer banner).
19. Log out and log in as **Farmer**, open **My Claims**, and click **Panam vandhadhu / Money received (Confirm & Close)**.
20. Click **Prepare Downloadable PDF Report** → **Download Report** (includes photos, EXIF notes, AI result — no Linear Probe row — trust band & weather-cap note, timeline, simulated payout, **v2 Evidence Snapshot Hash**, **Workflow Audit Trail Chain**, and QR code).
21. Log out and log in as **Admin** (`9000000005` / demo password) to show **Users & Roles**, **System Config**, **Audit Log**, **TNAU Advisories** (Thanjavur + Thiruvarur 2011 paddy plans), and **50-Claim Evaluation** (including the separate Stress Test table).
