"""Unit tests for trust-band weather cap consistency (scoring.py & claims_db.py)."""

import shutil
import tempfile
from pathlib import Path

import claims_db
import database
from scoring import classify_trust_band


def run_tests() -> None:
    # 1. Pure function tests
    assert classify_trust_band(85, "Contradicted") == "Medium", "High must cap to Medium on Contradicted"
    assert classify_trust_band(75, "Contradicted") == "Medium", "Boundary 75 must cap to Medium on Contradicted"
    assert classify_trust_band(74, "Contradicted") == "Medium", "Medium must stay Medium on Contradicted"
    assert classify_trust_band(50, "Contradicted") == "Medium", "Boundary 50 must stay Medium"
    assert classify_trust_band(49, "Contradicted") == "Low", "Low must stay Low"
    assert classify_trust_band(0, "Contradicted") == "Low", "Score 0 must stay Low"
    assert classify_trust_band(85, "Supported") == "High", "High must stay High on Supported"
    assert classify_trust_band(85, "Unavailable") == "High", "High must stay High on Unavailable"
    assert classify_trust_band(85, None) == "High", "High must stay High on None"
    assert classify_trust_band(60, "Supported") == "Medium"
    assert classify_trust_band(30, "Supported") == "Low"
    print("[PASS] classify_trust_band: High capped on Contradicted; Medium/Low/Supported/Unavailable verified")

    # 2. DB query consistency (get_officer_claims, get_insurer_claims, get_senior_approver_claims)
    tmp_dir = Path(tempfile.mkdtemp(prefix="hp_score_test_"))
    orig_db = database.DB_PATH
    try:
        database.DB_PATH = tmp_dir / "score.db"
        database.init_db()
        database.create_user("F", "9300000001", "pass123", "farmer", "Orathanadu")
        fid = database.get_all_users()[0]["id"]
        cid = database.create_claim_record(fid, "Paddy", "Flood", 2.0, 10.78, 79.13, "Orathanadu", "cap test", "2026-12-20", "2026-12-21T06:00:00Z", "On time", 48.0)
        with database.get_connection() as conn:
            conn.execute(
                "UPDATE claims SET status = 'ESCALATED TO SENIOR', evidence_score = 88, weather_status = 'Contradicted' WHERE id = ?;",
                (cid,),
            )
            conn.commit()

        # Officer queue + filter
        assert claims_db.get_officer_claims(trust_filter="High") == [], "Contradicted score 88 must NOT match High filter!"
        med_claims = claims_db.get_officer_claims(trust_filter="Medium")
        assert len(med_claims) == 1 and med_claims[0]["trust_band"] == "Medium" and med_claims[0]["trust_band_capped"] is True

        # Insurer view
        ins = claims_db.get_insurer_claims()
        assert len(ins) == 1 and ins[0]["trust_band"] == "Medium" and ins[0]["trust_band_capped"] is True

        # Senior approver view
        sr = claims_db.get_senior_approver_claims()
        assert len(sr) == 1 and sr[0]["trust_band"] == "Medium" and sr[0]["trust_band_capped"] is True

        print("[PASS] DB trust_band consistency: Officer filter, Insurer, and Senior Approver all cap High -> Medium")
    finally:
        database.DB_PATH = orig_db
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    run_tests()
