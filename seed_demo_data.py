"""Seed 8 clearly marked [DEMO STAGE] claims covering every HarvestProof workflow stage.

Improvements:
- Picks distinct real Wikimedia Commons photos from eval_data/genuine/ that do NOT overlap
  with real uploaded claim #4 (`drought_upload_claim4_*`), avoiding false duplicate flags.
- Computes REAL 16-char hex perceptual dhashes via `compute_dhash()` (never non-hex `demo000...`).
- Labels photo notes clearly as `[DEMO reference photo]`.
- Safe to run twice (idempotent). Preserves all real claims (#1-#4 and UI submissions).
"""

import json
from datetime import date, timedelta
from pathlib import Path

from PIL import Image

from database import (
    add_audit_log,
    add_claim_event,
    add_photo_record,
    add_stage_history,
    create_claim_record,
    get_connection,
    init_db,
)
from deadline import utc_now_iso
from duplicates import compute_dhash
from evidence import compute_bytes_sha256, issue_report_hash
from seed_users import seed_default_users

ROOT = Path(__file__).resolve().parent
DEMO_MARKER = "[DEMO STAGE:"


def _get_distinct_demo_photos() -> list[Path]:
    """Select free-licensed Commons photos NOT overlapping with real uploads/claim_4."""
    genuine_dir = ROOT / "eval_data" / "genuine"
    if genuine_dir.is_dir():
        commons = sorted(
            p for p in genuine_dir.glob("*.jpg")
            if p.is_file() and "upload_claim4" not in p.name
        )
        if commons:
            # Prefer a diverse mix across flood, drought, and healthy Commons photos
            return commons
    return []


def repair_existing_demo_photo_hashes() -> int:
    """Safely update ONLY [DEMO STAGE] claims (#5-#12) to distinct Commons photos + valid hex dhash."""
    commons = _get_distinct_demo_photos()
    if len(commons) < 8:
        return 0
    updated = 0
    with get_connection() as conn:
        demo_claims = conn.execute(
            """
            SELECT id, claimed_damage FROM claims
            WHERE description LIKE ?
            ORDER BY id ASC;
            """,
            (f"%{DEMO_MARKER}%",),
        ).fetchall()
        for idx, c in enumerate(demo_claims):
            cid = int(c["id"])
            photo_rows = conn.execute(
                "SELECT id, photo_hash, file_path FROM photos WHERE claim_id = ? ORDER BY id ASC;",
                (cid,),
            ).fetchall()
            if not photo_rows:
                continue
            p_row = photo_rows[0]
            # Only repair if fake non-hex hash or pointing to claim_4 copy
            cur_hash = str(p_row["photo_hash"] or "")
            cur_path = str(p_row["file_path"] or "")
            needs_fix = cur_hash.startswith("demo") or "upload_claim4" in cur_path
            if not needs_fix:
                continue
            src = commons[idx % len(commons)]
            with Image.open(src) as im:
                real_dhash = compute_dhash(im.convert("RGB"))
            sha_hex = compute_bytes_sha256(src.read_bytes())
            conn.execute(
                """
                UPDATE photos
                SET file_path = ?, photo_hash = ?, sha256_hash = ?, quality_note = ?
                WHERE id = ?;
                """,
                (
                    str(src),
                    real_dhash,
                    sha_hex,
                    "DEMO reference photo (distinct Commons image; valid dhash)",
                    int(p_row["id"]),
                ),
            )
            conn.execute("UPDATE claims SET duplicate_count = 0 WHERE id = ?;", (cid,))
            updated += 1
        conn.commit()
    if updated:
        # Re-seal repaired demo claims with explicit audit log entry
        with get_connection() as conn:
            demo_ids = [
                int(r["id"]) for r in conn.execute(
                    "SELECT id FROM claims WHERE description LIKE ? ORDER BY id ASC;",
                    (f"%{DEMO_MARKER}%",),
                ).fetchall()
            ]
        for cid in demo_ids:
            issue_report_hash(cid, "seed_demo_data.py")
            add_audit_log(
                "seed_demo_data.py",
                "admin",
                "DEMO_PHOTO_HASH_REPAIRED",
                "claims",
                cid,
                "Replaced non-hex demo hash / claim_4 overlap with distinct Commons photo and real dhash.",
            )
    return updated


def seed_all_stage_demo_claims() -> None:
    """Insert 8 [DEMO] claims spanning Submitted -> Closed, Escalated, Failed Payout, and Appealed."""
    init_db()
    seed_default_users()

    with get_connection() as conn:
        existing_demo = int(
            conn.execute(
                "SELECT COUNT(*) FROM claims WHERE description LIKE ?;",
                (f"%{DEMO_MARKER}%",),
            ).fetchone()[0]
        )
        if existing_demo > 0:
            repaired = repair_existing_demo_photo_hashes()
            print(f"[SKIP] {existing_demo} [DEMO STAGE] claim(s) already exist (repaired={repaired}). Safe to run twice.")
            return
        farmer = conn.execute("SELECT id, name FROM users WHERE role = 'farmer' ORDER BY id ASC LIMIT 1;").fetchone()
        if farmer is None:
            print("[ERR] No farmer account found.")
            return

    farmer_id = int(farmer["id"])
    farmer_name = str(farmer["name"])
    sample_photos = _get_distinct_demo_photos()
    today = date.today()

    # 8 realistic stage specs (clearly marked as [DEMO STAGE: ...])
    specs = [
        ("Submitted", "Paddy", "Flood", "Orathanadu", 2.0, "Flood", 0.78, 72, "Supported", "On time", 0, None, None, 0),
        ("OFFICER REVIEW", "Paddy", "Drought", "Mannargudi", 3.0, "Drought", 0.82, 81, "Supported", "On time", 0, None, None, 0),
        ("NEEDS MORE EVIDENCE", "Paddy", "Flood", "Pattukkottai", 1.5, "Flood", 0.41, 48, "Unavailable", "On time", 0, None, None, 0),
        ("Officer Verified", "Banana", "Flood", "Thanjavur", 2.5, "Flood", 0.74, 77, "Supported", "On time", 0, None, None, 0),
        ("ESCALATED TO SENIOR", "Paddy", "Flood", "Kumbakonam", 6.0, "Flood", 0.85, 88, "Supported", "On time", 65000.0, "High-value claim (>= INR 50,000)", None, 0),
        ("PAID", "Paddy", "Drought", "Thiruvaiyaru", 2.0, "Drought", 0.80, 84, "Supported", "On time", 22000.0, None, "Insurer Accepted", 1),
        ("PAYMENT FAILED", "Sugarcane", "Drought", "Needamangalam", 2.2, "Drought", 0.77, 79, "Supported", "On time", 18500.0, None, "Insurer Accepted", 1),
        ("APPEAL REQUESTED", "Paddy", "Flood", "Papanasam", 1.8, "healthy", 0.69, 44, "Contradicted", "Late", None, "Disputed/appealed claim", "Insurer Rejected", 0),
    ]

    with get_connection() as conn:
        has_bank = conn.execute("SELECT id FROM farmer_bank_profiles WHERE farmer_id = ?;", (farmer_id,)).fetchone()
        if not has_bank:
            conn.execute(
                """
                INSERT INTO farmer_bank_profiles (farmer_id, account_holder, bank_name, ifsc, last_four_digits, updated_at)
                VALUES (?, ?, 'Demo State Bank (Simulated)', 'SBIN0001234', '4321', ?);
                """,
                (farmer_id, farmer_name, utc_now_iso()),
            )
            conn.commit()

    for idx, (status, crop, dmg, village, acres, ai_lbl, ai_conf, score, w_st, r_st, amt, esc_rsn, ins_dec, locked) in enumerate(specs, start=1):
        created_at = utc_now_iso()
        if status == "OFFICER REVIEW":
            from datetime import datetime, timezone
            created_at = (datetime.now(timezone.utc) - timedelta(hours=60)).replace(microsecond=0).isoformat().replace("+00:00", "Z")

        ev_date = (today - timedelta(days=1 if r_st == "On time" else 5)).isoformat()
        desc = f"{DEMO_MARKER} {status}] Prototype walkthrough demo claim #{idx} ({crop} / {dmg})."
        cid = create_claim_record(
            farmer_id=farmer_id,
            crop=crop,
            claimed_damage=dmg,
            area_acres=acres,
            latitude=10.78 + idx * 0.015,
            longitude=79.13 + idx * 0.018,
            village=village,
            description=desc,
            event_date=ev_date,
            created_at=created_at,
            report_status=r_st,
            deadline_hours_left=48.0 if r_st == "On time" else -48.0,
        )

        if sample_photos:
            src = sample_photos[(idx - 1) % len(sample_photos)]
            with Image.open(src) as im:
                real_dhash = compute_dhash(im.convert("RGB"))
            sha_hex = compute_bytes_sha256(src.read_bytes()) if src.is_file() else ""
            add_photo_record(
                claim_id=cid,
                file_path=str(src),
                label="NE Corner",
                taken_at=created_at,
                ai_label=ai_lbl,
                ai_confidence=ai_conf,
                photo_hash=real_dhash,
                quality_note="DEMO reference photo (distinct Commons image; valid dhash)",
                photo_role="damage",
                overlay_path="",
                sha256_hash=sha_hex,
                round_number=1,
            )

        with get_connection() as conn:
            conn.execute(
                """
                UPDATE claims
                SET status = ?,
                    ai_damage = ?,
                    ai_confidence = ?,
                    affected_percent = ?,
                    weather_status = ?,
                    weather_note = ?,
                    evidence_score = ?,
                    score_breakdown = ?,
                    duplicate_count = 0,
                    approved_amount = ?,
                    escalation_reason = ?,
                    insurer_decision = ?,
                    request_reason = ?,
                    rejection_reason = ?,
                    final_decision_locked = ?,
                    current_stage_started_at = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    status,
                    ai_lbl,
                    ai_conf,
                    round(22.0 + idx * 6.5, 1),
                    w_st,
                    f"Demo weather status: {w_st}",
                    score,
                    json.dumps([{"component": "Demo summary score", "points": score, "max_or_cap": "100", "detail": "Seeded by seed_demo_data.py"}]),
                    amt,
                    esc_rsn,
                    ins_dec,
                    "Close-up photo blurry; please upload a clearer stem/water-level shot." if status == "NEEDS MORE EVIDENCE" else "",
                    "Photos appear mostly healthy and rainfall contradicted flood claim." if status == "APPEAL REQUESTED" else "",
                    locked,
                    created_at,
                    created_at,
                    cid,
                ),
            )
            if status in ("PAID", "PAYMENT FAILED"):
                conn.execute(
                    """
                    INSERT INTO payouts (
                        claim_id, farmer_id, approved_amount, status, account_holder,
                        bank_name, ifsc, last_four_digits, transaction_ref,
                        simulated_paid_at, failure_reason, initiated_by, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, 'Demo State Bank (Simulated)', 'SBIN0001234', '4321', ?, ?, ?, 'Insurance Officer', ?);
                    """,
                    (
                        cid,
                        farmer_id,
                        amt,
                        status,
                        farmer_name,
                        f"SIM-DEMO-{cid:04d}",
                        utc_now_iso() if status == "PAID" else None,
                        "Simulated IFSC mismatch for retry demo." if status == "PAYMENT FAILED" else "",
                        utc_now_iso(),
                    ),
                )
            if status == "APPEAL REQUESTED":
                conn.execute(
                    """
                    INSERT INTO appeals (
                        claim_id, farmer_id, original_decision, original_rejection_reason,
                        appeal_reason, evidence_paths, status, created_at
                    )
                    VALUES (?, ?, 'Insurer Rejected', 'Photos appeared mostly healthy and weather contradicted.',
                            'Floodwater drained before photos were taken; submitting canal witness note.', '[]', 'APPEAL REQUESTED', ?);
                    """,
                    (cid, farmer_id, utc_now_iso()),
                )
            conn.commit()

        add_stage_history(cid, None, "Submitted", f"Farmer: {farmer_name}", "Demo seed submit", created_at)
        if status != "Submitted":
            add_stage_history(cid, "Submitted", status, "HarvestProof Demo Seeder", desc, utc_now_iso())
        add_claim_event(cid, "HarvestProof Demo Seeder", status, desc, utc_now_iso())
        add_audit_log("seed_demo_data.py", "admin", "DEMO_CLAIM_SEEDED", "claims", cid, status)
        issue_report_hash(cid, "HarvestProof Demo Seeder")
        print(f"[OK] Seeded [DEMO] claim #{cid}: {status} ({crop} / {dmg}, {village})")

    print("\nDemo seeding complete! 8 [DEMO STAGE] claims created across all workflow stages.")


if __name__ == "__main__":
    seed_all_stage_demo_claims()
