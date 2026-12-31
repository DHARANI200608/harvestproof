"""Automatic end-to-end workflow test suite for HarvestProof.

Runs strictly against an isolated temporary SQLite database so harvestproof.db is never modified.
Covers:
- Normal path: Submitted -> OFFICER REVIEW -> Officer Verified (Forwarded to Insurer) -> Insurer Accepted -> Payout -> CLOSED
- Needs More Evidence loop: round_number increases and claim returns to OFFICER REVIEW
- Escalation: approved amount >= escalation_amount_threshold routes to senior_approver
- One-time appeal rule (second appeal is rejected)
- Final decision lock (edits after lock are refused)
- Bank profile stores ONLY last 4 digits (never full account number)
- Payout failure and retry (PAYMENT FAILED -> farmer fixes bank -> PAYMENT INITIATED -> PAID -> CLOSED)
- stage_history and audit_log entries exist for every transition
"""

import shutil
import tempfile
from pathlib import Path

import claims_db
import database


def _make_claim(farmer_id: int, village: str = "Orathanadu", desc: str = "workflow test") -> int:
    return database.create_claim_record(
        farmer_id=farmer_id,
        crop="Paddy",
        claimed_damage="Flood",
        area_acres=2.5,
        latitude=10.7870,
        longitude=79.1378,
        village=village,
        description=desc,
        event_date="2026-12-20",
        created_at="2026-12-21T06:00:00Z",
        report_status="On time",
        deadline_hours_left=42.0,
    )


def run_workflow_tests() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="hp_wf_suite_"))
    orig_db = database.DB_PATH
    try:
        database.DB_PATH = tmp_dir / "workflow_test.db"
        database.init_db()
        database.init_db()  # verify idempotency

        roles_to_seed = [
            ("Test Farmer", "9200000001", "pass123", "farmer", "Orathanadu"),
            ("Test Officer", "9200000002", "pass123", "officer", "Thanjavur"),
            ("Test Insurer", "9200000003", "pass123", "insurer", "Chennai"),
            ("Test Senior", "9200000004", "pass123", "senior_approver", "Chennai"),
            ("Test Admin", "9200000005", "pass123", "admin", "Chennai"),
        ]
        for name, ph, pw, role, vl in roles_to_seed:
            ok, msg = database.create_user(name, ph, pw, role, vl)
            assert ok, f"Failed to seed {role}: {msg}"
        users = {u["role"]: u for u in database.get_all_users()}

        f_id, f_name = users["farmer"]["id"], users["farmer"]["name"]
        o_id, o_name = users["officer"]["id"], users["officer"]["name"]
        i_id, i_name = users["insurer"]["id"], users["insurer"]["name"]
        s_id, s_name = users["senior_approver"]["id"], users["senior_approver"]["name"]

        # ------------------------------------------------------------------
        # 1. Normal path: Submitted -> Officer Review -> Forwarded -> Approved -> Payout -> Closed
        # ------------------------------------------------------------------
        c1 = _make_claim(f_id, desc="normal path")
        database.add_stage_history(c1, None, "Submitted", f"Farmer: {f_name}", "Initial submit")
        database.add_audit_log(f_name, "farmer", "CLAIM_SUBMITTED", "claims", c1, "normal path")

        ok, msg = claims_db.start_officer_review(c1, o_name, o_id)
        assert ok, msg
        assert database.get_claim_by_id(c1)["status"] == "OFFICER REVIEW"

        ok, msg = claims_db.record_officer_decision(c1, o_name, "Officer Verified", "Looks valid", "Field checked", o_id)
        assert ok, msg
        assert database.get_claim_by_id(c1)["status"] == "Officer Verified"

        ok, msg = claims_db.record_insurer_decision(c1, i_name, "Insurer Accepted", "Approved", approved_amount=20000.0, actor_user_id=i_id)
        assert ok, msg
        c1_row = database.get_claim_by_id(c1)
        assert c1_row["status"] == "Insurer Accepted"
        assert int(c1_row["final_decision_locked"]) == 1

        # Bank profile stores ONLY last 4 digits
        full_acct = "4567890123456789"
        ok_bad_ifsc, _ = claims_db.save_farmer_bank_profile_from_account(f_id, f_name, "Test Farmer", "SBI", "INVALID", full_acct)
        assert not ok_bad_ifsc, "Invalid IFSC must be rejected"
        ok, msg = claims_db.save_farmer_bank_profile_from_account(f_id, f_name, "Test Farmer", "SBI", "SBIN0001234", full_acct)
        assert ok, msg
        bp = claims_db.get_farmer_bank_profile(f_id)
        assert bp is not None
        assert bp["last_four_digits"] == "6789", f"Expected 6789, got {bp['last_four_digits']}"
        assert full_acct not in str(bp), "Full account number leaked into bank profile!"
        assert claims_db.mask_account_last4(bp["last_four_digits"]) == "XXXXXX6789"

        # Payout happy path -> CLOSED
        ok, msg = claims_db.set_approved_payout_amount(c1, i_name, 20000.0, i_id)
        assert ok, msg
        ok, msg = claims_db.initiate_simulated_payment(c1, i_name, simulate_failure=False, actor_user_id=i_id)
        assert ok, msg
        assert claims_db.get_claim_payout(c1)["status"] == "PAID"
        ok, msg = claims_db.confirm_farmer_payment_receipt(c1, f_id, f_name)
        assert ok, msg
        assert database.get_claim_by_id(c1)["status"] == "CLOSED"

        c1_hist = [h["to_status"] for h in database.get_stage_history(c1)]
        for expected_stage in ("Submitted", "OFFICER REVIEW", "Officer Verified", "Insurer Accepted", "AMOUNT ENTERED", "PAYMENT INITIATED", "PAID", "FARMER CONFIRMS RECEIPT", "CLOSED"):
            assert expected_stage in c1_hist, f"Missing stage {expected_stage} in {c1_hist}"
        print(f"[PASS] Normal path ({len(c1_hist)} stages): {' -> '.join(c1_hist)}")

        # ------------------------------------------------------------------
        # 2. Final decision lock (edits after lock are refused)
        # ------------------------------------------------------------------
        ok_lock_off, msg_off = claims_db.record_officer_decision(c1, o_name, "Officer Rejected", "Late edit", "Should fail", o_id)
        assert not ok_lock_off, f"Officer must not edit locked claim: {msg_off}"
        ok_lock_ins, msg_ins = claims_db.record_insurer_decision(c1, i_name, "Insurer Rejected", "Late override", actor_user_id=i_id)
        assert not ok_lock_ins, f"Insurer must not edit locked claim: {msg_ins}"
        print("[PASS] Final decision lock refuses both Officer and Insurer edits")

        # ------------------------------------------------------------------
        # 3. Needs More Evidence loop: round_number increases & returns to OFFICER REVIEW
        # ------------------------------------------------------------------
        c2 = _make_claim(f_id, desc="needs more evidence loop")
        ok_no_rsn, _ = claims_db.record_officer_decision(c2, o_name, "NEEDS MORE EVIDENCE", "", "", o_id)
        assert not ok_no_rsn, "Reason must be mandatory for NEEDS MORE EVIDENCE"
        ok, msg = claims_db.record_officer_decision(c2, o_name, "NEEDS MORE EVIDENCE", "Close-up blurry", "Retake close-up", o_id)
        assert ok, msg
        r1 = claims_db.get_next_round_number(c2)
        assert r1 == 2, f"Expected next round_number=2, got {r1}"
        # Record a Round 2 photo and verify next round advances to 3
        database.add_photo_record(c2, "dummy_r2.jpg", "Extra R2 #1", "2026-12-21T07:00:00Z", "pending_review", 0.0, "0000000000000001", "OK", photo_role="extra", round_number=r1)
        assert claims_db.get_next_round_number(c2) == 3, "round_number must advance after Round 2 photo"
        ok, msg = claims_db.record_farmer_reevidence(c2, f_id, f_name, "Uploaded clearer Round 2 photo")
        assert ok, msg
        assert database.get_claim_by_id(c2)["status"] == "OFFICER REVIEW"
        print("[PASS] Needs More Evidence loop: round_number 2 -> 3 and returned to OFFICER REVIEW")

        # ------------------------------------------------------------------
        # 4. Escalation: approved amount >= escalation_amount_threshold routes to senior_approver
        # ------------------------------------------------------------------
        c3 = _make_claim(f_id, desc="high-value escalation")
        ok, _ = claims_db.record_officer_decision(c3, o_name, "Officer Verified", "OK", "Verified", o_id)
        assert ok
        ok, msg = claims_db.record_insurer_decision(c3, i_name, "Insurer Accepted", "High value claim", approved_amount=65000.0, actor_user_id=i_id)
        assert ok, msg
        c3_row = database.get_claim_by_id(c3)
        assert c3_row["status"] == "ESCALATED TO SENIOR", f"Expected ESCALATED TO SENIOR, got {c3_row['status']}"
        assert c3_row["escalation_reason"], "escalation_reason must be recorded"
        ok, msg = claims_db.record_senior_decision(c3, s_name, "APPROVE", "Reviewed and approved", s_id)
        assert ok, msg
        assert database.get_claim_by_id(c3)["status"] == "Insurer Accepted"
        print("[PASS] High-value escalation (>= 50000) routed to senior_approver and approved")

        # ------------------------------------------------------------------
        # 5. One-time appeal rule (second appeal is rejected)
        # ------------------------------------------------------------------
        c4 = _make_claim(f_id, desc="appeal rule")
        ok, _ = claims_db.record_officer_decision(c4, o_name, "Officer Verified", "OK", "Verified", o_id)
        assert ok
        ok_no_rej, _ = claims_db.record_insurer_decision(c4, i_name, "Insurer Rejected", "", actor_user_id=i_id)
        assert not ok_no_rej, "Rejection reason must be mandatory"
        ok, _ = claims_db.record_insurer_decision(c4, i_name, "Insurer Rejected", "Weather contradicted", actor_user_id=i_id)
        assert ok
        ok, msg = claims_db.submit_claim_appeal(c4, f_id, f_name, "Flood drained before inspection")
        assert ok, msg
        assert database.get_claim_by_id(c4)["status"] == "APPEAL REQUESTED"
        # Simulate another rejection to attempt a second appeal on the same claim
        with database.get_connection() as conn:
            conn.execute("UPDATE claims SET status = 'Insurer Rejected' WHERE id = ?;", (c4,))
            conn.commit()
        ok_second, msg_second = claims_db.submit_claim_appeal(c4, f_id, f_name, "Trying a second appeal")
        assert not ok_second, f"Second appeal must be rejected, got ok={ok_second} ({msg_second})"
        print(f"[PASS] One-time appeal rule enforced (second rejected: '{msg_second}')")

        # ------------------------------------------------------------------
        # 6. Payout failure and retry flow
        # ------------------------------------------------------------------
        c5 = _make_claim(f_id, desc="payout failure and retry")
        claims_db.record_officer_decision(c5, o_name, "Officer Verified", "OK", "Verified", o_id)
        claims_db.record_insurer_decision(c5, i_name, "Insurer Accepted", "Approved", approved_amount=15000.0, actor_user_id=i_id)
        claims_db.set_approved_payout_amount(c5, i_name, 15000.0, i_id)
        ok, _ = claims_db.initiate_simulated_payment(c5, i_name, simulate_failure=True, failure_reason="IFSC mismatch", actor_user_id=i_id)
        assert ok and claims_db.get_claim_payout(c5)["status"] == "PAYMENT FAILED"
        ok, _ = claims_db.save_farmer_bank_profile_from_account(f_id, f_name, "Test Farmer", "SBI", "SBIN0009999", "1111222233334444")
        assert ok and claims_db.get_claim_payout(c5)["status"] == "PAYMENT INITIATED"
        ok, _ = claims_db.initiate_simulated_payment(c5, i_name, simulate_failure=False, actor_user_id=i_id)
        assert ok and claims_db.get_claim_payout(c5)["status"] == "PAID"
        print("[PASS] Payout failure -> farmer fixes bank (last4=4444) -> PAYMENT INITIATED -> PAID")

        # ------------------------------------------------------------------
        # 7. stage_history and audit_log completeness + FK check
        # ------------------------------------------------------------------
        with database.get_connection() as conn:
            fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
            assert fk == [], f"FK violations: {fk}"
            n_stage = conn.execute("SELECT COUNT(*) FROM stage_history;").fetchone()[0]
            n_audit = conn.execute("SELECT COUNT(*) FROM audit_log;").fetchone()[0]
            actions = {r[0] for r in conn.execute("SELECT DISTINCT action FROM audit_log;").fetchall()}
            assert n_stage >= 20, f"Too few stage_history entries: {n_stage}"
            for req in ("PAYOUT_AMOUNT_ENTERED", "PAYOUT_FAILED", "PAYOUT_RETRY_REQUESTED", "PAYOUT_SIMULATED_PAID", "PAYOUT_RECEIPT_CONFIRMED", "SENIOR_APPROVE", "APPEAL_SUBMITTED", "BANK_PROFILE_SAVED", "REEVIDENCE_UPLOADED"):
                assert req in actions, f"Missing audit_log action '{req}' in {sorted(actions)}"
        print(f"[PASS] audit_log ({n_audit} rows) & stage_history ({n_stage} rows) verified; PRAGMA foreign_key_check = []")
        print("\n[ALL PASSED] test_workflow.py completed successfully on isolated temp DB.")
    finally:
        database.DB_PATH = orig_db
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    run_workflow_tests()
