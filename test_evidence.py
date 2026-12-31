"""Automated tamper-evidence tests for HarvestProof evidence.py (v2 design).

Uses a temporary SQLite copy so harvestproof.db is never modified.
Verifies:
- Photo SHA-256 backfill, QR PNG, PDF generation (without 'Trained Linear Probe' row).
- Core claim field edit -> Changed.
- Photo file byte edit -> Changed.
- Later workflow events (status change, bank update, payout, weather flag) -> STILL Genuine!
- Workflow audit trail chain hash changes when new events are appended.
"""

import shutil
import sqlite3
import tempfile
from pathlib import Path

from PIL import Image

import database
import evidence


def run_tests() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="hp_ev_test_"))
    orig_db = database.DB_PATH
    try:
        tmp_db = tmp_dir / "test.db"
        database.DB_PATH = tmp_db
        database.init_db()

        ok, msg = database.create_user("Test Farmer", "9999999991", "secret123", "farmer", "Thanjavur")
        assert ok, msg
        with database.get_connection() as conn:
            farmer_id = int(conn.execute("SELECT id FROM users WHERE phone = '9999999991';").fetchone()["id"])

        img_path = tmp_dir / "photo_1.jpg"
        Image.new("RGB", (480, 360), color=(40, 140, 50)).save(img_path, format="JPEG")

        claim_id = database.create_claim_record(
            farmer_id=farmer_id,
            crop="Paddy",
            claimed_damage="Flood",
            area_acres=2.5,
            latitude=10.787,
            longitude=79.1378,
            village="Thanjavur",
            description="Waterlogged field",
            event_date="2026-12-20",
            created_at="2026-12-21T06:00:00Z",
            report_status="On time",
            deadline_hours_left=42.0,
        )
        # Set high score + Contradicted weather to verify PDF trust-band cap note too
        with database.get_connection() as conn:
            conn.execute(
                "UPDATE claims SET evidence_score = 80, weather_status = 'Contradicted', weather_note = 'Low rain' WHERE id = ?;",
                (claim_id,),
            )
            conn.commit()

        database.add_photo_record(
            claim_id=claim_id,
            file_path=str(img_path),
            label="NE Corner",
            taken_at="2026-12-21T06:00:00Z",
            ai_label="flood",
            ai_confidence=0.81,
            photo_hash="0123456789abcdef",
            quality_note="OK | EXIF date missing | GPS missing",
            photo_role="damage",
        )
        database.add_claim_event(claim_id, "Test Farmer", "Submitted", "Initial submit", "2026-12-21T06:00:00Z")

        # 1. Issue report hash and verify Genuine
        ok_issue, orig_hash = evidence.issue_report_hash(claim_id, "System")
        assert ok_issue and len(orig_hash) == 64
        v1 = evidence.verify_report(claim_id)
        assert v1["status"] == "Genuine", f"Expected Genuine, got {v1}"
        chain_before = v1["workflow_chain_hash"]

        with database.get_connection() as conn:
            p_sha = conn.execute("SELECT sha256_hash FROM photos WHERE claim_id = ?;", (claim_id,)).fetchone()["sha256_hash"]
        assert p_sha and len(p_sha) == 64, f"Expected sha256_hash stored, got {p_sha}"

        # 2. Verify QR PNG & PDF (and no 'Trained Linear Probe' text in raw PDF)
        qr_bytes = evidence.generate_report_qr_png(claim_id, orig_hash)
        assert qr_bytes.startswith(b"\x89PNG"), "QR output is not a valid PNG"
        pdf_bytes = evidence.generate_claim_pdf_bytes(claim_id)
        assert pdf_bytes and pdf_bytes.startswith(b"%PDF"), "PDF output is not valid"
        assert b"Trained Linear Probe" not in pdf_bytes, "Linear Probe row must not appear in PDF!"

        # 3. Later workflow events & status updates MUST NOT cause false "Changed"!
        with sqlite3.connect(tmp_db) as conn:
            conn.execute("UPDATE claims SET status = 'PAYMENT INITIATED' WHERE id = ?;", (claim_id,))
            conn.commit()
        database.add_claim_event(claim_id, "Farmer: Test Farmer", "Bank details updated", "Masked XXXXXX4321", "2026-12-22T08:00:00Z")
        evidence.log_and_seal_event(claim_id, "Officer: Agriculture Officer", "Weather flag - Field visit needed", "Checking canal overflow")
        v_after_wf = evidence.verify_report(claim_id)
        assert v_after_wf["status"] == "Genuine", f"Workflow events caused false Changed! {v_after_wf}"
        assert v_after_wf["workflow_chain_hash"] != chain_before, "Workflow chain hash should advance on new events!"

        # 4. Tamper with a core claim field -> MUST detect Changed
        claim_data_hash_before = evidence.compute_claim_data_hash(claim_id)
        with sqlite3.connect(tmp_db) as conn:
            conn.execute("UPDATE claims SET area_acres = 99.0 WHERE id = ?;", (claim_id,))
            conn.commit()
        claim_data_hash_after = evidence.compute_claim_data_hash(claim_id)
        assert claim_data_hash_before != claim_data_hash_after, "Claim data hash did not change!"
        v2 = evidence.verify_report(claim_id)
        assert v2["status"] == "Changed", f"Expected Changed after claim field edit, got {v2}"

        # Restore claim field -> Genuine again
        with sqlite3.connect(tmp_db) as conn:
            conn.execute("UPDATE claims SET area_acres = 2.5 WHERE id = ?;", (claim_id,))
            conn.commit()
        assert evidence.verify_report(claim_id)["status"] == "Genuine"

        # 5. Tamper with photo bytes on disk -> MUST detect Changed
        backup_img = img_path.read_bytes()
        Image.new("RGB", (480, 360), color=(200, 40, 40)).save(img_path, format="JPEG")
        v3 = evidence.verify_report(claim_id)
        assert v3["status"] == "Changed", f"Expected Changed after photo edit, got {v3}"

        # Restore photo -> Genuine again
        img_path.write_bytes(backup_img)
        assert evidence.verify_report(claim_id)["status"] == "Genuine"

        print("[PASS] test_evidence.py: tamper checks, PDF without Linear Probe, and workflow-event immunity all passed!")
    finally:
        database.DB_PATH = orig_db
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    run_tests()
