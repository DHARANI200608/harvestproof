"""Unit tests for EXIF notes, geocoding helper, weather-flag review, and TNAU _split_points."""

import io
import shutil
import tempfile
import unittest.mock as mock
from contextlib import ExitStack
from datetime import date
from pathlib import Path

from PIL import Image

import database
import farmer
import officer
import seed_tnau_entries


def _make_jpeg_bytes(exif_date: str | None = None, with_gps: bool = False) -> bytes:
    im = Image.new("RGB", (320, 240), color=(50, 140, 60))
    buf = io.BytesIO()
    if exif_date or with_gps:
        exif = Image.Exif()
        if exif_date:
            exif[306] = exif_date  # DateTime tag
        if with_gps:
            # Minimal GPS IFD (tag 0x8825)
            gps_ifd = exif.get_ifd(0x8825)
            gps_ifd[1] = "N"
            gps_ifd[3] = "E"
        im.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        im.save(buf, format="JPEG")
    return buf.getvalue()


def run_tests() -> None:
    # 1. EXIF note builder tests
    d_claim = date(2026, 12, 20)
    note_no_exif = farmer.build_exif_note(_make_jpeg_bytes(), d_claim)
    assert "EXIF date missing" in note_no_exif and "GPS missing" in note_no_exif, note_no_exif

    note_match = farmer.build_exif_note(_make_jpeg_bytes("2026:12:21 10:15:00", with_gps=True), d_claim)
    assert "EXIF date present (2026-12-21)" in note_match
    assert "EXIF date matches claim date" in note_match
    assert "GPS present" in note_match, note_match

    note_mismatch = farmer.build_exif_note(_make_jpeg_bytes("2026:11:01 08:00:00", with_gps=False), d_claim)
    assert "EXIF date does not match claim date" in note_mismatch and "GPS missing" in note_mismatch, note_mismatch
    print("[PASS] build_exif_note: missing / matching+GPS / non-matching verified")

    # 2. _geocode_village with mocked HTTP response and mocked network failure
    fake_resp = mock.MagicMock()
    fake_resp.raise_for_status.return_value = None
    fake_resp.json.return_value = {
        "results": [
            {"name": "Orathanadu", "admin2": "Thanjavur", "admin1": "Tamil Nadu", "latitude": 10.6254, "longitude": 79.2546}
        ]
    }
    with mock.patch("requests.get", return_value=fake_resp):
        hits = farmer._geocode_village("Orathanadu")
        assert len(hits) == 1 and hits[0]["lat"] == 10.6254 and "Thanjavur" in hits[0]["label"], hits

    with mock.patch("requests.get", side_effect=ConnectionError("offline")):
        empty = farmer._geocode_village("Orathanadu")
        assert empty == [], f"Expected graceful empty list on network error, got {empty}"
    print("[PASS] _geocode_village: mocked match & offline failure handled gracefully")

    # 3. _split_points on all 6 TNAU entries
    for idx, entry in enumerate(seed_tnau_entries.ENTRIES, start=1):
        rec_pts = farmer._split_points(entry["recovery"])
        rep_pts = farmer._split_points(entry["replant"])
        assert len(rec_pts) >= 1 and len(rep_pts) >= 1, f"Empty bullet list on entry {idx}"
        # Confirm "P. fluorescens" is NOT split inside Entry 6
        if idx == 6:
            assert any("P. fluorescens" in pt for pt in rec_pts), f"P. fluorescens incorrectly split: {rec_pts}"
    print("[PASS] _split_points: all 6 TNAU entries split cleanly (P. fluorescens preserved)")

    # 4. Weather flag review logic (isolated temp DB)
    tmp_dir = Path(tempfile.mkdtemp(prefix="hp_wf_flag_"))
    orig_db = database.DB_PATH
    try:
        database.DB_PATH = tmp_dir / "wf_flag.db"
        database.init_db()
        database.create_user("F", "9400000001", "pass123", "farmer", "Orathanadu")
        database.create_user("O", "9400000002", "pass123", "officer", "Thanjavur")
        users = {u["role"]: u for u in database.get_all_users()}
        fid = users["farmer"]["id"]
        o_user = users["officer"]

        cid = database.create_claim_record(fid, "Paddy", "Flood", 2.0, 10.78, 79.13, "Orathanadu", "wf test", "2026-12-20", "2026-12-21T06:00:00Z", "On time", 48.0)
        with database.get_connection() as conn:
            conn.execute("UPDATE claims SET status = 'OFFICER REVIEW', weather_status = 'Contradicted' WHERE id = ?;", (cid,))
            conn.commit()

        def _click_wf(choice_label: str, reason_text: str):
            with ExitStack() as st:
                st.enter_context(mock.patch.object(officer, "section_header"))
                st.enter_context(mock.patch.object(officer.st, "warning"))
                st.enter_context(mock.patch.object(officer.st, "info"))
                st.enter_context(mock.patch.object(officer.st, "error"))
                st.enter_context(mock.patch.object(officer.st, "success"))
                st.enter_context(mock.patch.object(officer.st, "rerun"))
                st.enter_context(mock.patch.object(officer.st, "radio", return_value=choice_label))
                st.enter_context(mock.patch.object(officer.st, "text_input", return_value=reason_text))
                st.enter_context(mock.patch.object(officer.st, "button", return_value=True))
                officer._render_weather_flag_box(database.get_claim_by_id(cid), o_user)

        # Field visit needed -> status MUST stay OFFICER REVIEW
        _click_wf("Field visit needed", "Scheduling visit near canal")
        assert database.get_claim_by_id(cid)["status"] == "OFFICER REVIEW"

        # Verified -> status MUST stay OFFICER REVIEW
        _click_wf("Verified: weather explained (dam release / river overflow / other)", "Grand Anicut release verified")
        assert database.get_claim_by_id(cid)["status"] == "OFFICER REVIEW"

        # Ask farmer to explain -> moves to NEEDS MORE EVIDENCE
        _click_wf("Ask farmer to explain (sends the claim back as Needs More Evidence)", "Please confirm water source")
        assert database.get_claim_by_id(cid)["status"] == "NEEDS MORE EVIDENCE"

        evs = database.get_claim_events(cid)
        wf_evs = [e for e in evs if str(e["action"]).startswith("Weather flag")]
        assert len(wf_evs) == 3, f"Expected 3 weather flag claim_events, got {wf_evs}"
        audits = [a for a in database.get_audit_logs() if a["action"] == "WEATHER_FLAG_REVIEWED"]
        assert len(audits) == 3, f"Expected 3 WEATHER_FLAG_REVIEWED audit logs, got {audits}"
        print("[PASS] _render_weather_flag_box: Field visit & Verified keep status; Ask farmer -> NEEDS MORE EVIDENCE; 3 events & 3 audit logs recorded")

        # 5. Drought vs Flood copy check (ensure Drought does NOT show Flood wording)
        d_sub, d_warn, d_opts = officer._get_weather_flag_copy("Drought")
        assert "higher" in d_sub.lower() and "drought" in d_sub.lower(), d_sub
        assert "flood" not in d_warn.lower() and "dam release" not in d_warn.lower(), d_warn
        assert not any("dam release" in k.lower() for k in d_opts), d_opts

        f_sub, f_warn, f_opts = officer._get_weather_flag_copy("Flood")
        assert "low" in f_sub.lower() and "dam release" in f_warn.lower(), (f_sub, f_warn)
        assert any("dam release" in k.lower() for k in f_opts), f_opts

        d_cid = database.create_claim_record(fid, "Paddy", "Drought", 1.5, 10.96, 78.08, "Karur", "dry spell", "2026-12-30", "2026-12-30T06:00:00Z", "On time", 60.0)
        with database.get_connection() as conn:
            conn.execute(
                "UPDATE claims SET status = 'OFFICER REVIEW', weather_status = 'Contradicted', "
                "weather_note = '30-day rain up to 2026-12-30 was 37.0 mm (> 25 mm starting threshold via forecast).' WHERE id = ?;",
                (d_cid,),
            )
            conn.commit()
        with ExitStack() as st:
            hdr_mock = st.enter_context(mock.patch.object(officer, "section_header"))
            warn_mock = st.enter_context(mock.patch.object(officer.st, "warning"))
            st.enter_context(mock.patch.object(officer.st, "info"))
            st.enter_context(mock.patch.object(officer.st, "radio", return_value="Field visit needed"))
            st.enter_context(mock.patch.object(officer.st, "text_input", return_value=""))
            st.enter_context(mock.patch.object(officer.st, "button", return_value=False))
            officer._render_weather_flag_box(database.get_claim_by_id(d_cid), o_user)
        assert "higher" in hdr_mock.call_args[0][1].lower(), hdr_mock.call_args
        warn_arg = warn_mock.call_args[0][0]
        assert "37.0 mm" in warn_arg and "dam release" not in warn_arg.lower(), warn_arg
        print("[PASS] _render_weather_flag_box: Drought shows high-rainfall wording & weather_note (no Flood/dam release text)")
    finally:
        database.DB_PATH = orig_db
        shutil.rmtree(tmp_dir, ignore_errors=True)

    print("\n[ALL PASSED] test_features.py completed successfully.")


if __name__ == "__main__":
    run_tests()
