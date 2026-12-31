"""Farmer portal: submit claim, track timeline, re-upload, appeal, payouts, baseline, advisor, progression."""

import io
import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import numpy as np
import streamlit as st
from PIL import Image

from ai_model import assess_claim_photos
from alerts import check_storm_alert
from claims_db import (
    NEEDS_EVIDENCE_STATUSES,
    REJECTED_STATUSES,
    confirm_farmer_payment_receipt,
    get_claim_appeals,
    get_claim_payout,
    get_farmer_bank_profile,
    get_next_round_number,
    mask_account_last4,
    record_farmer_reevidence,
    save_farmer_bank_profile_from_account,
    submit_claim_appeal,
)
from database import (
    add_audit_log,
    add_claim_event,
    add_photo_record,
    add_stage_history,
    create_claim_record,
    get_farmer_claims,
    update_claim_analysis,
)
from deadline import evaluate_deadline, format_ist, utc_now_iso
from duplicates import compute_dhash, summarize_claim_duplicates
from evidence import compute_bytes_sha256, issue_report_hash
from farmer_checks import render_full_claim_evidence
from features import (
    NO_ADVISORY_MESSAGE,
    add_followup_photo,
    check_submission_completeness,
    get_all_tnau_advisories,
    get_farmer_baselines,
    link_baseline_to_claim,
    query_tnau_advisories,
    save_baseline_record,
)
from i18n import t
from probe import predict_claim_probe
from quality import REQUIRED_SLOTS
from region import analyze_region
from scoring import compute_evidence_score
from ui_theme import (
    render_metric_row,
    render_simulated_payout_banner,
    section_header,
    status_badge,
)
from weather import OPEN_METEO_ATTRIBUTION, check_weather_support

# ---------------------------------------------------------------------------
# CAPTURE MODE (single place to change)
#   "upload"  -> farmers upload photos from gallery/files (DEFAULT for this demo)
#   "camera"  -> live camera-only capture (implemented, kept as a future feature)
# ---------------------------------------------------------------------------
CAPTURE_MODE = "upload"

# Backward-compatible alias: older code/docs use TEST_MODE (True = upload allowed).
TEST_MODE = CAPTURE_MODE == "upload"

UPLOADS_DIR = Path(__file__).resolve().parent / "uploads"
CROPS = ("Paddy", "Banana", "Sugarcane", "Cotton", "Maize", "Other")
DAMAGE_TYPES = ("Flood", "Drought", "Pest")
DEFAULT_LAT = 10.7870
DEFAULT_LON = 79.1378

EXIF_DATE_WINDOW_DAYS = 3  # photo taken on damage date up to 3 days later counts as matching


def _read_uploaded_slot(file_obj) -> Optional[tuple[Image.Image, bytes]]:
    """Decode a Streamlit UploadedFile or CameraInput into a PIL Image and raw bytes."""
    if file_obj is None:
        return None
    raw_bytes = file_obj.getvalue()
    image = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    return image, raw_bytes


def _exif_info(raw_bytes: bytes) -> dict:
    """Read capture date and GPS presence from ORIGINAL uploaded bytes (EXIF is lost after re-saving)."""
    result: dict = {"date": None, "gps": False}
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            exif = im.getexif()
            if not exif:
                return result
            raw_date = None
            try:
                exif_ifd = exif.get_ifd(0x8769)
                raw_date = exif_ifd.get(36867) or exif_ifd.get(36868)
            except Exception:
                raw_date = None
            raw_date = raw_date or exif.get(306)
            if raw_date:
                try:
                    result["date"] = datetime.strptime(
                        str(raw_date).strip()[:19], "%Y:%m:%d %H:%M:%S"
                    ).date()
                except Exception:
                    result["date"] = None
            try:
                gps_ifd = exif.get_ifd(0x8825)
                result["gps"] = bool(gps_ifd) and len(gps_ifd) > 0
            except Exception:
                result["gps"] = False
    except Exception:
        pass
    return result


def build_exif_note(raw_bytes: bytes, claim_date: date) -> str:
    """Plain-text EXIF note for the officer. Missing EXIF is only a flag, never a rejection."""
    info = _exif_info(raw_bytes)
    parts = []
    if info["date"] is None:
        parts.append("EXIF date missing")
    else:
        parts.append(f"EXIF date present ({info['date'].isoformat()})")
        delta_days = (info["date"] - claim_date).days
        if 0 <= delta_days <= EXIF_DATE_WINDOW_DAYS:
            parts.append("EXIF date matches claim date")
        else:
            parts.append("EXIF date does not match claim date")
    parts.append("GPS present" if info["gps"] else "GPS missing")
    return " | ".join(parts)


def _exif_missing(raw_bytes: bytes) -> bool:
    """True when the photo has no EXIF capture date."""
    return _exif_info(raw_bytes)["date"] is None


GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"


def _geocode_village(name: str) -> list[dict]:
    """Find a village/town in India using the free Open-Meteo geocoding API."""
    try:
        import requests

        resp = requests.get(
            GEOCODE_URL,
            params={"name": name, "count": 5, "language": "en", "format": "json", "countryCode": "IN"},
            timeout=8,
        )
        resp.raise_for_status()
        results = resp.json().get("results") or []
    except Exception:
        return []
    matches = []
    for r in results:
        try:
            parts = [r.get("name"), r.get("admin2"), r.get("admin1")]
            label = ", ".join(str(x) for x in parts if x)
            matches.append(
                {"label": label, "lat": round(float(r["latitude"]), 5), "lon": round(float(r["longitude"]), 5)}
            )
        except Exception:
            continue
    return matches


def _cb_find_location(prefix: str, village_key: str, lat_key: str, lon_key: str) -> None:
    """Button callback: look up the typed village and fill latitude/longitude."""
    name = str(st.session_state.get(village_key, "")).strip()
    matches: list[dict] = []
    if not name:
        msg = "Type the village name first."
    else:
        matches = _geocode_village(name)
        if matches:
            msg = f"Location set to: {matches[0]['label']} ({matches[0]['lat']}, {matches[0]['lon']}). Please check it."
        else:
            msg = "Village not found or no internet. Enter latitude/longitude manually."
    st.session_state[f"{prefix}_geo_matches"] = matches
    st.session_state[f"{prefix}_geo_pick"] = 0
    st.session_state[f"{prefix}_geo_msg"] = msg
    if matches:
        st.session_state[lat_key] = matches[0]["lat"]
        st.session_state[lon_key] = matches[0]["lon"]


def _cb_pick_location(prefix: str, lat_key: str, lon_key: str) -> None:
    """Dropdown callback: use the match the farmer picked."""
    matches = st.session_state.get(f"{prefix}_geo_matches") or []
    idx = int(st.session_state.get(f"{prefix}_geo_pick", 0))
    if 0 <= idx < len(matches):
        st.session_state[lat_key] = matches[idx]["lat"]
        st.session_state[lon_key] = matches[idx]["lon"]
        st.session_state[f"{prefix}_geo_msg"] = (
            f"Location set to: {matches[idx]['label']} ({matches[idx]['lat']}, {matches[idx]['lon']}). Please check it."
        )


def _render_location_finder(village_key: str, lat_key: str, lon_key: str, prefix: str) -> None:
    """Button + optional dropdown that fills latitude/longitude from the village name."""
    st.session_state.setdefault(lat_key, DEFAULT_LAT)
    st.session_state.setdefault(lon_key, DEFAULT_LON)
    st.button(
        "Find location from village",
        key=f"{prefix}_geo_btn",
        on_click=_cb_find_location,
        args=(prefix, village_key, lat_key, lon_key),
        use_container_width=True,
    )
    msg = st.session_state.get(f"{prefix}_geo_msg")
    if msg:
        st.caption(msg)
    matches = st.session_state.get(f"{prefix}_geo_matches") or []
    if len(matches) > 1:
        st.selectbox(
            "Not the right place? Pick another",
            options=list(range(len(matches))),
            format_func=lambda i: matches[i]["label"],
            key=f"{prefix}_geo_pick",
            on_change=_cb_pick_location,
            args=(prefix, lat_key, lon_key),
        )
    lat_now = st.session_state.get(lat_key, DEFAULT_LAT)
    lon_now = st.session_state.get(lon_key, DEFAULT_LON)
    st.caption(f"[Check on Google Maps](https://www.google.com/maps?q={lat_now},{lon_now})")


@st.fragment(run_every=3600)
def _render_live_hourly_countdown(event_date_str: str, event_time_str: str, lang: str) -> None:
    """Hourly live 72-hour countdown widget on the Farmer page."""
    info = evaluate_deadline(
        event_date_str=event_date_str,
        reference_utc_str=None,
        event_time_str=event_time_str,
    )
    hours_left = info["hours_remaining"]
    if info["banner_color"] == "green":
        st.success(f"⏱️ {t('deadline_on_time', lang, hours=hours_left)}")
    elif info["banner_color"] == "orange":
        st.warning(f"⏱️ {t('deadline_urgent', lang, hours=max(0.0, hours_left))}")
    else:
        st.error(f"⏱️ {t('deadline_late', lang, hours=abs(hours_left))}")
    st.caption(f"{info['granularity_note']} (Auto-refreshes hourly.)")


def _save_claim_and_run_checks(
    user: dict,
    crop: str,
    claimed_damage: str,
    area_acres: float,
    latitude: float,
    longitude: float,
    village: str,
    description: str,
    event_date_str: str,
    event_time_str: str,
    slot_images: dict[str, tuple[Image.Image, bytes]],
    baseline_images: list[tuple[Image.Image, bytes]],
    quality_report: dict,
    baseline_id: Optional[int] = None,
) -> int:
    """Persist claim + photos, run AI/region/weather/duplicate/scoring checks, log audit & seal hash."""
    created_utc = utc_now_iso()
    deadline_info = evaluate_deadline(
        event_date_str=event_date_str,
        reference_utc_str=created_utc,
        event_time_str=event_time_str,
    )
    claim_date_obj = date.fromisoformat(event_date_str[:10])

    claim_id = create_claim_record(
        farmer_id=user["id"],
        crop=crop,
        claimed_damage=claimed_damage,
        area_acres=area_acres,
        latitude=latitude,
        longitude=longitude,
        village=village,
        description=description,
        event_date=event_date_str,
        event_time=event_time_str,
        created_at=created_utc,
        report_status=deadline_info["status"],
        deadline_hours_left=deadline_info["hours_remaining"],
        baseline_id=baseline_id,
    )

    if baseline_id:
        link_baseline_to_claim(baseline_id, claim_id)

    add_stage_history(
        claim_id=claim_id,
        from_status=None,
        to_status="Submitted",
        actor=f"Farmer: {user['name']}",
        reason=f"{crop} / {claimed_damage} ({area_acres:.2f} acres)",
        created_at=created_utc,
    )
    add_claim_event(
        claim_id=claim_id,
        actor=f"Farmer: {user['name']}",
        action="Submitted",
        note=f"{crop} / {claimed_damage} ({area_acres:.2f} acres) in {village}",
        created_at=created_utc,
    )
    add_audit_log(user["name"], "farmer", "CLAIM_SUBMITTED", "claims", claim_id, f"{crop}/{claimed_damage} in {village}")

    claim_dir = UPLOADS_DIR / f"claim_{claim_id}"
    claim_dir.mkdir(parents=True, exist_ok=True)

    pil_by_slot: dict[str, Image.Image] = {}
    slot_hashes: dict[str, str] = {}
    for slot, (img, _) in slot_images.items():
        pil_by_slot[slot] = img
        slot_hashes[slot] = compute_dhash(img)

    ai_result = assess_claim_photos(pil_by_slot, claimed_damage=claimed_damage)
    probe_result = predict_claim_probe(list(pil_by_slot.values()))

    exif_missing_count = 0
    affected_values: list[float] = []
    for idx, slot in enumerate(REQUIRED_SLOTS, start=1):
        img, raw_bytes = slot_images[slot]
        safe_slot = slot.lower().replace(" ", "_").replace("-", "_")
        orig_path = claim_dir / f"{idx}_{safe_slot}.jpg"
        img.save(orig_path, format="JPEG", quality=92)
        sha256_hex = compute_bytes_sha256(orig_path.read_bytes())

        region_res = analyze_region(img)
        affected_values.append(region_res["affected_percent"])
        overlay_path = claim_dir / f"{idx}_{safe_slot}_overlay.png"
        region_res["overlay_image"].save(overlay_path, format="PNG")

        exif_note = build_exif_note(raw_bytes, claim_date_obj)
        if "EXIF date missing" in exif_note:
            exif_missing_count += 1
        base_note = quality_report["per_slot_notes"].get(slot, "OK")
        full_note = f"{base_note} | {exif_note}"

        photo_ai = ai_result["per_photo"].get(slot, {})
        add_photo_record(
            claim_id=claim_id,
            file_path=str(orig_path),
            label=slot,
            taken_at=created_utc,
            ai_label=str(photo_ai.get("label", "Unavailable")),
            ai_confidence=float(photo_ai.get("confidence", 0.0)),
            photo_hash=slot_hashes[slot],
            quality_note=full_note,
            photo_role="damage",
            overlay_path=str(overlay_path),
            sha256_hash=sha256_hex,
            round_number=1,
        )

    for b_idx, (b_img, b_raw) in enumerate(baseline_images[:5], start=1):
        b_path = claim_dir / f"baseline_{b_idx}.jpg"
        b_img.save(b_path, format="JPEG", quality=92)
        add_photo_record(
            claim_id=claim_id,
            file_path=str(b_path),
            label=f"Before #{b_idx}",
            taken_at=created_utc,
            ai_label="baseline",
            ai_confidence=0.0,
            photo_hash=compute_dhash(b_img),
            quality_note=f"Baseline healthy field photo | {build_exif_note(b_raw, claim_date_obj)}",
            photo_role="baseline",
            overlay_path="",
            sha256_hash=compute_bytes_sha256(b_path.read_bytes()),
            round_number=1,
        )

    dup_summary = summarize_claim_duplicates(
        slot_hashes=slot_hashes,
        current_claim_id=claim_id,
        current_created_at=created_utc,
        slot_images=pil_by_slot,
        enable_deep_checks=True,
        use_clip=True,
    )
    weather_res = check_weather_support(
        claimed_damage=claimed_damage,
        event_date_str=event_date_str,
        latitude=latitude,
        longitude=longitude,
    )
    score_res = compute_evidence_score(
        claimed_damage=claimed_damage,
        per_photo_ai=ai_result["per_photo"],
        duplicate_photo_count=dup_summary["duplicate_photo_count"],
        weather_status=weather_res["status"],
        report_status=deadline_info["status"],
        expected_photo_count=len(REQUIRED_SLOTS),
    )
    mean_affected = round(float(np.mean(affected_values)), 1) if affected_values else 0.0

    update_claim_analysis(
        claim_id=claim_id,
        status="AI Checked",
        ai_damage=ai_result["claim_label"],
        ai_confidence=ai_result["claim_confidence"],
        probe_damage=probe_result["label"],
        probe_confidence=probe_result["confidence"],
        affected_percent=mean_affected,
        weather_status=weather_res["status"],
        weather_note=weather_res["note"],
        evidence_score=score_res["score"],
        score_breakdown=json.dumps(score_res["breakdown"]),
        duplicate_count=dup_summary["duplicate_photo_count"],
    )
    now_ai = utc_now_iso()
    add_stage_history(
        claim_id=claim_id,
        from_status="Submitted",
        to_status="AI Checked",
        actor="HarvestProof System",
        reason=f"Score={score_res['score']}/100, AI={ai_result['claim_label']}",
        created_at=now_ai,
    )
    add_claim_event(
        claim_id=claim_id,
        actor="HarvestProof System",
        action="AI Checked",
        note=(
            f"CLIP={ai_result['claim_label']} ({ai_result['claim_confidence']:.0%}), "
            f"Score={score_res['score']}/100, Weather={weather_res['status']}, "
            f"Duplicates={dup_summary['duplicate_photo_count']}, "
            f"EXIF date missing on {exif_missing_count}/{len(REQUIRED_SLOTS)} photos (officer review flag only)"
        ),
        created_at=now_ai,
    )
    issue_report_hash(claim_id=claim_id, issued_by="HarvestProof System")
    return claim_id


def render_submit_claim_view(user: dict, lang: str = "en") -> None:
    """Render the guided 5-photo Farmer claim submission view with Evidence Coach & Tamil+English labels."""
    section_header(
        t("nav_farmer_submit", lang),
        "Take 5 clear photos from all 4 corners and a close-up of the damaged crop.",
        "📷",
    )

    # CAPTURE_MODE is set once at the top of this file ("upload" or "camera").
    mode_choice = st.radio(
        "Photo mode",
        options=["Upload from gallery", "Live camera"],
        index=0 if CAPTURE_MODE == "upload" else 1,
        horizontal=True,
        key="capture_mode_choice",
        help="Upload: choose photos already saved on this device. Live camera: take the photos now with the camera.",
    )
    upload_allowed = mode_choice == "Upload from gallery"

    if not upload_allowed:
        st.warning(t("camera_mode_banner", lang))

    col_meta1, col_meta2 = st.columns(2)
    with col_meta1:
        crop = st.selectbox(t("crop_label", lang), options=CROPS)
        claimed_damage = st.selectbox(t("damage_label", lang), options=DAMAGE_TYPES)
        area_acres = st.number_input(t("area_label", lang), min_value=0.1, max_value=500.0, value=2.0, step=0.25)
        st.session_state.setdefault("claim_village", user.get("village", ""))
        village = st.text_input(t("village_label", lang), key="claim_village")
    with col_meta2:
        _render_location_finder("claim_village", "claim_lat", "claim_lon", "claim")
        latitude = st.number_input(t("lat_label", lang), format="%.5f", key="claim_lat")
        longitude = st.number_input(t("lon_label", lang), format="%.5f", key="claim_lon")
        event_date = st.date_input(t("event_date_label", lang), value=date.today(), max_value=date.today())
        use_exact_time = st.checkbox("Provide approximate damage time (optional)")
        event_time_str = ""
        if use_exact_time:
            event_time_str = st.time_input("Damage Time (IST)").strftime("%H:%M")

    # Optional link to a saved Storm-Ready Baseline
    baselines = get_farmer_baselines(int(user["id"]))
    selected_baseline_id: Optional[int] = None
    if baselines:
        options = [None] + [b["id"] for b in baselines]
        selected_baseline_id = st.selectbox(
            "Link Storm-Ready Baseline (optional)",
            options=options,
            format_func=lambda bid: (
                "None (no baseline linked)"
                if bid is None
                else next(
                    f"Baseline #{b['id']} — {b['crop']} ({b['village']}, {format_ist(b['created_at'])})"
                    for b in baselines if b["id"] == bid
                )
            ),
        )

    description = st.text_area(t("note_label", lang), placeholder="Water level, crop stage, or visible damage...")

    storm = check_storm_alert(latitude=latitude, longitude=longitude)
    if storm.get("active"):
        st.warning(
            f"⛈️ **{t('storm_alert_title', lang)}:** "
            f"{t('storm_alert_body', lang, mm=storm['max_rain_mm'])} "
            f"(Threshold: {storm['threshold_mm']:.1f} mm • Peak: {storm['peak_date']} • {OPEN_METEO_ATTRIBUTION})"
        )

    _render_live_hourly_countdown(event_date.isoformat(), event_time_str, lang)

    section_header("Five Guided Field Photographs", icon="📸")
    if upload_allowed:
        st.info(
            "📌 Upload original photos taken on the damage date, not screenshots or forwarded images."
        )
    slot_images: dict[str, tuple[Image.Image, bytes]] = {}
    exif_missing_slots: list[str] = []
    photo_cols = st.columns(2)
    for idx, slot in enumerate(REQUIRED_SLOTS):
        with photo_cols[idx % 2]:
            if upload_allowed:
                file_obj = st.file_uploader(
                    f"{slot} (Required)",
                    type=["jpg", "jpeg", "png", "webp"],
                    key=f"upload_{slot}",
                )
            else:
                file_obj = st.camera_input(f"{slot} (Camera Required)", key=f"cam_{slot}")
            decoded = _read_uploaded_slot(file_obj)
            if decoded is not None:
                slot_images[slot] = decoded
                st.image(decoded[0], caption=slot, use_container_width=True)
                if upload_allowed:
                    st.caption(f"🔎 {build_exif_note(decoded[1], event_date)}")
                    if _exif_missing(decoded[1]):
                        exif_missing_slots.append(slot)

    if upload_allowed and exif_missing_slots:
        st.info(
            f"ℹ️ {len(exif_missing_slots)} photo(s) have no EXIF date "
            "(WhatsApp, screenshots and some apps remove it). You can still submit; the officer will review. "
            "Photos straight from your phone camera work best."
        )

    with st.expander("Optional: Inline Baseline ('Before') Photos (up to 5)"):
        st.caption(t("baseline_note", lang))
        baseline_images: list[tuple[Image.Image, bytes]] = []
        if upload_allowed:
            base_files = st.file_uploader(
                "Upload up to 5 healthy baseline photos",
                type=["jpg", "jpeg", "png", "webp"],
                accept_multiple_files=True,
                key="baseline_uploads",
            )
            for bf in (base_files or [])[:5]:
                decoded = _read_uploaded_slot(bf)
                if decoded is not None:
                    baseline_images.append(decoded)
        else:
            b_cam = st.camera_input("Capture baseline photo (optional)", key="baseline_cam")
            decoded = _read_uploaded_slot(b_cam)
            if decoded is not None:
                baseline_images.append(decoded)

    # Evidence Coach (plain-language checklist + existing quality checks)
    section_header(t("coach_header", lang), t("coach_guidance_note", lang), "🧭")
    if upload_allowed:
        st.caption("Upload original photos taken on the damage date, not screenshots or forwarded images.")
    coach_report = check_submission_completeness(
        slot_images=slot_images,
        event_date_val=event_date,
        latitude=latitude,
        longitude=longitude,
        village=village,
        lang=lang,
    )
    chk_cols = st.columns(2)
    for idx, item in enumerate(coach_report["checklist"]):
        with chk_cols[idx % 2]:
            icon = "✅" if item["ok"] else "⚠️"
            st.markdown(f"**{icon} {item['item']}:** {item['message']}")

    if coach_report["warnings"]:
        for warn in coach_report["warnings"]:
            st.warning(warn)
    elif len(slot_images) == len(REQUIRED_SLOTS):
        st.success(t("coach_all_ok", lang))

    all_five_present = len(slot_images) == len(REQUIRED_SLOTS)
    if not all_five_present:
        st.error(t("missing_photos_error", lang))

    if st.button(
        t("nav_farmer_submit", lang),
        type="primary",
        disabled=not all_five_present,
        use_container_width=True,
    ):
        if not village.strip():
            st.error("Village / Taluk is required.")
            return
        with st.spinner("Running CLIP AI checks, region analysis, duplicate scan, and Open-Meteo check..."):
            new_claim_id = _save_claim_and_run_checks(
                user=user,
                crop=crop,
                claimed_damage=claimed_damage,
                area_acres=float(area_acres),
                latitude=float(latitude),
                longitude=float(longitude),
                village=village.strip(),
                description=description,
                event_date_str=event_date.isoformat(),
                event_time_str=event_time_str,
                slot_images=slot_images,
                baseline_images=baseline_images,
                quality_report=coach_report,
                baseline_id=selected_baseline_id,
            )
        st.success(f"✅ Claim #{new_claim_id} submitted! Open 'My Claims' to see your timeline and report.")


def render_farmer_claims_view(user: dict, lang: str = "en") -> None:
    """List farmer claims with live timeline, re-upload extra evidence, appeal once, follow-ups & payout confirm."""
    section_header(t("nav_farmer_claims", lang), "Track every stage from submission to payout.", "📋")
    claims = get_farmer_claims(int(user["id"]))
    if not claims:
        st.info("You have not submitted any claims yet. Open 'Submit Claim' to file your first claim.")
        return

    render_metric_row(
        [
            ("Total Claims", str(len(claims)), "Submitted by you", "leaf"),
            ("Needs More Info", str(sum(1 for c in claims if c["status"] in NEEDS_EVIDENCE_STATUSES)), "Action needed", "gold"),
            ("Approved / Paid", str(sum(1 for c in claims if c["status"] in ("Insurer Accepted", "APPROVED", "AMOUNT ENTERED", "PAYMENT INITIATED", "PAID", "CLOSED"))), "In progress / done", "leaf"),
        ]
    )

    for claim in claims:
        cid = int(claim["id"])
        title = (
            f"Claim #{cid} — {claim['crop']} ({claim['claimed_damage']}) | "
            f"{claim['status']} | Score: {claim.get('evidence_score') or 0}/100 | "
            f"{format_ist(claim['created_at'])}"
        )
        with st.expander(title, expanded=(cid == int(claims[0]["id"]))):
            st.markdown(status_badge(claim["status"]), unsafe_allow_html=True)

            # Action 1: Confirm simulated payout receipt
            payout = get_claim_payout(cid)
            if payout and payout["status"] == "PAID":
                render_simulated_payout_banner()
                st.success(
                    f"Simulated payout of **INR {float(payout['approved_amount']):,.2f}** marked PAID "
                    f"(Ref: `{payout.get('transaction_ref')}`, Bank: `{mask_account_last4(payout.get('last_four_digits') or '')}`)."
                )
                if st.button(
                    "Money received (Confirm and close)",
                    type="primary",
                    key=f"confirm_rcpt_{cid}",
                    use_container_width=True,
                ):
                    ok, msg = confirm_farmer_payment_receipt(cid, int(user["id"]), user["name"])
                    st.success(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()

            # Action 2: Re-upload extra photos when Officer requests more evidence
            if claim["status"] in NEEDS_EVIDENCE_STATUSES:
                st.warning(
                    f"📸 **More Evidence Needed:** {claim.get('request_reason') or 'Please upload clearer photos.'}"
                )
                st.caption("Upload original photos taken on the damage date, not screenshots or forwarded images.")
                next_rnd = get_next_round_number(cid)
                extra_files = st.file_uploader(
                    f"Upload extra photos (Round {next_rnd})",
                    type=["jpg", "jpeg", "png", "webp"],
                    accept_multiple_files=True,
                    key=f"reev_files_{cid}",
                )
                reev_note = st.text_input("Explain the new photos", key=f"reev_note_{cid}")
                if st.button(
                    f"Send Round {next_rnd} Evidence",
                    type="primary",
                    key=f"reev_btn_{cid}",
                    use_container_width=True,
                ):
                    if not extra_files:
                        st.error("Please upload at least one extra photo.")
                    else:
                        claim_dir = UPLOADS_DIR / f"claim_{cid}"
                        claim_dir.mkdir(parents=True, exist_ok=True)
                        try:
                            claim_date_obj = date.fromisoformat(str(claim["event_date"])[:10])
                        except Exception:
                            claim_date_obj = date.today()
                        for idx, ef in enumerate(extra_files, start=1):
                            dec = _read_uploaded_slot(ef)
                            if dec is None:
                                continue
                            img, raw_b = dec
                            out_p = claim_dir / f"round{next_rnd}_{idx}.jpg"
                            img.save(out_p, format="JPEG", quality=90)
                            sha_hex = compute_bytes_sha256(out_p.read_bytes())
                            add_photo_record(
                                claim_id=cid,
                                file_path=str(out_p),
                                label=f"Extra R{next_rnd} #{idx}",
                                taken_at=utc_now_iso(),
                                ai_label="pending_review",
                                ai_confidence=0.0,
                                photo_hash=compute_dhash(img),
                                quality_note=f"Re-uploaded evidence | {build_exif_note(raw_b, claim_date_obj)}",
                                photo_role="extra",
                                overlay_path="",
                                sha256_hash=sha_hex,
                                round_number=next_rnd,
                            )
                        ok, msg = record_farmer_reevidence(cid, int(user["id"]), user["name"], reev_note)
                        st.success(msg) if ok else st.error(msg)
                        if ok:
                            st.rerun()

            # Action 3: One-time Appeal on rejected claims
            existing_appeals = get_claim_appeals(cid)
            if claim["status"] in REJECTED_STATUSES and not existing_appeals:
                with st.expander("Appeal this rejection (1 time only)"):
                    ap_reason = st.text_area("Why should this decision be reviewed?", key=f"ap_reason_{cid}")
                    ap_files = st.file_uploader(
                        "Optional new evidence photos",
                        type=["jpg", "jpeg", "png", "webp"],
                        accept_multiple_files=True,
                        key=f"ap_files_{cid}",
                    )
                    if st.button("Submit Appeal", key=f"ap_btn_{cid}", type="primary"):
                        saved_paths = []
                        if ap_files:
                            ap_dir = UPLOADS_DIR / f"claim_{cid}" / "appeals"
                            ap_dir.mkdir(parents=True, exist_ok=True)
                            for idx, af in enumerate(ap_files, start=1):
                                dec = _read_uploaded_slot(af)
                                if dec:
                                    out_p = ap_dir / f"appeal_{idx}.jpg"
                                    dec[0].save(out_p, format="JPEG", quality=90)
                                    saved_paths.append(str(out_p))
                        ok, msg = submit_claim_appeal(cid, int(user["id"]), user["name"], ap_reason, saved_paths)
                        st.success(msg) if ok else st.error(msg)
                        if ok:
                            st.rerun()

            # Action 4: Damage Progression Follow-up Upload
            with st.expander("📈 Upload Follow-up Photo (Damage Progression)"):
                fu_file = st.file_uploader("Upload follow-up photo", type=["jpg", "jpeg", "png", "webp"], key=f"fu_file_{cid}")
                fu_note = st.text_input("Observation note (e.g., Day 5 after rain)", key=f"fu_note_{cid}")
                if st.button("Save Follow-up & Compare", key=f"fu_btn_{cid}"):
                    dec = _read_uploaded_slot(fu_file)
                    if dec is None:
                        st.error("Please select a follow-up photo first.")
                    else:
                        with st.spinner("Running AI & affected-area comparison..."):
                            ok, _, msg = add_followup_photo(cid, int(user["id"]), user["name"], dec[0], fu_note)
                        st.success(msg) if ok else st.error(msg)
                        if ok:
                            st.rerun()

            render_full_claim_evidence(claim, lang=lang, key_prefix=f"farmer_{cid}")


def render_storm_baseline_view(user: dict, lang: str = "en") -> None:
    """Storm-Ready Baseline capture, Open-Meteo check vs storm_alert_rain_mm, and 72-hr countdown."""
    section_header(
        "Storm-Ready Baseline",
        "Save healthy field photos BEFORE heavy rain so you have strong before/after proof.",
        "⛈️",
    )
    c1, c2 = st.columns(2)
    with c1:
        crop = st.selectbox("Crop", options=CROPS, key="bl_crop")
        st.session_state.setdefault("bl_village", user.get("village", ""))
        village = st.text_input("Village", key="bl_village")
        area = st.number_input("Area (acres)", min_value=0.1, max_value=500.0, value=2.0, key="bl_area")
    with c2:
        _render_location_finder("bl_village", "bl_lat", "bl_lon", "bl")
        lat = st.number_input("Latitude", format="%.5f", key="bl_lat")
        lon = st.number_input("Longitude", format="%.5f", key="bl_lon")
        notes = st.text_input("Notes", placeholder="Healthy flowering paddy before forecast rain", key="bl_notes")

    storm = check_storm_alert(lat, lon)
    if storm.get("available"):
        if storm["active"]:
            st.error(
                f"🚨 Heavy rain forecast: **{storm['max_rain_mm']:.1f} mm** on {storm['peak_date']} "
                f"(threshold: {storm['threshold_mm']:.1f} mm). Capture your baseline NOW!"
            )
        else:
            st.success(
                f"3-day peak forecast rain: **{storm['max_rain_mm']:.1f} mm** on {storm['peak_date']} "
                f"(alert threshold: {storm['threshold_mm']:.1f} mm)."
            )
    else:
        st.info("Weather forecast currently unavailable offline. You can still save baseline photos.")
    st.caption(OPEN_METEO_ATTRIBUTION)

    files = st.file_uploader(
        "Upload up to 5 healthy field photos",
        type=["jpg", "jpeg", "png", "webp"],
        accept_multiple_files=True,
        key="bl_files",
    )
    if st.button("Save Storm-Ready Baseline", type="primary", use_container_width=True):
        imgs = []
        for f in (files or [])[:5]:
            dec = _read_uploaded_slot(f)
            if dec:
                imgs.append(dec[0])
        ok, bid, msg = save_baseline_record(
            farmer_id=int(user["id"]),
            farmer_name=user["name"],
            crop=crop,
            village=village,
            latitude=float(lat),
            longitude=float(lon),
            area_acres=float(area),
            notes=notes,
            images=imgs,
            forecast_rain_mm=float(storm.get("max_rain_mm") or 0.0),
        )
        st.success(msg) if ok else st.error(msg)
        if ok:
            st.rerun()

    st.divider()
    section_header("Saved Baselines", icon="🗂️")
    saved = get_farmer_baselines(int(user["id"]))
    if not saved:
        st.info("No Storm-Ready Baselines saved yet.")
        return
    for b in saved:
        with st.expander(f"Baseline #{b['id']} — {b['crop']} ({b['village']}) | {format_ist(b['created_at'])}"):
            linked = f"Claim #{b['linked_claim_id']}" if b.get("linked_claim_id") else "Not linked to a claim yet"
            st.write(f"**Linked:** {linked} | **Forecast rain:** {float(b.get('forecast_rain_mm') or 0):.1f} mm")
            # 72-hour reporting reminder from baseline timestamp
            b_date = str(b.get("created_at") or "")[:10]
            if b_date:
                _render_live_hourly_countdown(b_date, "", lang)
            b_paths = [p for p in b.get("photo_paths_list", []) if Path(p).is_file()]
            if b_paths:
                cols = st.columns(min(4, len(b_paths)))
                for i, bp in enumerate(b_paths):
                    with cols[i % len(cols)]:
                        st.image(bp, caption=f"Baseline #{b['id']} #{i + 1}", use_container_width=True)


def render_farmer_bank_view(user: dict) -> None:
    """Masked bank profile form: account entered once, ONLY last 4 digits saved."""
    section_header("Bank Details (Simulated)", "We ONLY save the last 4 digits of your account number.", "🏦")
    render_simulated_payout_banner()

    existing = get_farmer_bank_profile(int(user["id"]))
    if existing:
        st.success(
            f"**Saved Masked Profile:** {existing['account_holder']} | {existing['bank_name']} | "
            f"IFSC: `{existing['ifsc']}` | Account: **`{mask_account_last4(existing['last_four_digits'])}`**"
        )

    with st.form("farmer_bank_form"):
        holder = st.text_input("Account Holder Name", value=(existing or {}).get("account_holder", user["name"]))
        bank_name = st.text_input("Bank Name", value=(existing or {}).get("bank_name", ""))
        ifsc = st.text_input("IFSC Code (11 chars, e.g., SBIN0001234)", value=(existing or {}).get("ifsc", ""))
        acc_num = st.text_input(
            "Account Number (entered once; ONLY last 4 digits are saved)",
            type="password",
            help="Full account number is discarded immediately after extracting the last 4 digits.",
        )
        submitted = st.form_submit_button("Save Masked Bank Details", use_container_width=True)

    if submitted:
        ok, msg = save_farmer_bank_profile_from_account(
            farmer_id=int(user["id"]),
            farmer_name=user["name"],
            account_holder=holder,
            bank_name=bank_name,
            ifsc=ifsc,
            account_number=acc_num,
        )
        st.success(msg) if ok else st.error(msg)
        if ok:
            st.rerun()


STAGE_ORDER = ["Seedling / nursery", "Vegetative", "Reproductive", "Maturity / post-harvest"]
DAMAGE_LABELS = {"Flood": "Flood", "Drought": "Drought", "Pest": "Pest"}


def _split_points(text: str) -> list[str]:
    """Split sentence-style advisory text into short bullets. The wording itself is not changed."""
    raw = str(text or "").strip()
    if not raw:
        return []
    return [p.strip() for p in re.split(r"(?<!\bP\.)(?<=\.)\s+(?=[A-Z])", raw) if p.strip()]


def render_recovery_advisor_view() -> None:
    """Simple Recovery Advisor: pick what happened + crop stage, see short steps from verified TNAU rows only."""
    section_header(
        "Recovery Advisor",
        "Pick what happened and your crop stage. You will see short steps from the TNAU plan.",
        "\U0001F33F",
    )
    all_rows = get_all_tnau_advisories()
    if not all_rows:
        st.warning(NO_ADVISORY_MESSAGE)
        return

    with st.expander("District / crop (change only if needed)"):
        d_options = ["Any"] + sorted({r["district"] for r in all_rows})
        c_options = ["Any"] + sorted({r["crop"] for r in all_rows})
        d_sel = st.selectbox(
            "District",
            options=d_options,
            index=d_options.index("Thanjavur") if "Thanjavur" in d_options else 0,
            key="adv_district",
        )
        c_sel = st.selectbox(
            "Crop",
            options=c_options,
            index=c_options.index("Paddy") if "Paddy" in c_options else 0,
            key="adv_crop",
        )

    st.markdown("**Step 1. What happened?**")
    damage_options = sorted({r["damage_category"] for r in all_rows})
    dm_sel = st.radio(
        "What happened?",
        options=damage_options,
        horizontal=True,
        format_func=lambda d: DAMAGE_LABELS.get(d, d),
        label_visibility="collapsed",
        key="adv_damage",
    )

    st.markdown("**Step 2. Which stage is your crop?**")
    stages_here = [r["growth_stage"] for r in all_rows if r["damage_category"] == dm_sel]
    ordered = [g for g in STAGE_ORDER if g in stages_here] + sorted({g for g in stages_here if g not in STAGE_ORDER})
    gs_sel = st.selectbox(
        "Crop stage",
        options=["All stages"] + ordered,
        label_visibility="collapsed",
        key=f"adv_stage_{dm_sel}",
    )

    matches = query_tnau_advisories(d_sel, c_sel, dm_sel, "Any" if gs_sel == "All stages" else gs_sel)
    if not matches:
        st.warning(NO_ADVISORY_MESSAGE)
        st.caption(
            "Admins can add verified TNAU advisories (with exact source citation and date) "
            "from the Admin portal. HarvestProof never invents agricultural advice."
        )
        return

    for row in matches:
        with st.container(border=True):
            st.markdown(f"### {row['growth_stage']}")
            st.caption(f"{row['crop']} | {row['damage_category']} | {row['district']}")

            st.markdown("**What to do now**")
            for pt in _split_points(row["recovery_considerations"]):
                st.markdown(f"- {pt}")

            st.markdown("**If you plant again**")
            replant = str(row.get("replanting_considerations") or "")
            if replant.lower().startswith("no replanting"):
                st.caption(replant)
            else:
                for pt in _split_points(replant):
                    st.markdown(f"- {pt}")

            if row.get("monitoring_notes"):
                st.info(row["monitoring_notes"])

            with st.expander("Source (tap to see)"):
                st.write(row["source_citation"])
                st.caption(f"Source date: {row['source_date']}")

    with st.expander("Words explained"):
        st.caption("General meanings to help you read the steps. These are not part of the TNAU plan.")
        st.markdown(
            "- **ADT, CO, White Ponni:** names of rice varieties (ADT comes from Aduthurai).\n"
            "- **Short duration variety:** rice that is ready to harvest sooner.\n"
            "- **SRI:** System of Rice Intensification, a way of growing rice with less seed and less water.\n"
            "- **Drum seeder:** a hand-pulled drum that sows pre-sprouted seed in rows.\n"
            "- **ZnSO4:** zinc sulphate, a zinc fertilizer.\n"
            "- **FYM:** farmyard manure.\n"
            "- **Pseudomonas fluorescens:** a helpful bacteria product used for disease protection.\n"
            "- **Samba:** the main rice season, roughly August to January.\n"
            "- **False smut:** a fungal disease of rice grains."
        )
