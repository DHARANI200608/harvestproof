"""Shared Streamlit UI components for displaying AI, region, score, deadline, PDF, and audit checks."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from claims_db import get_claim_appeals, get_claim_payout, is_claim_pending_overdue, mask_account_last4
from database import get_claim_events, get_claim_photos, get_stage_history
from deadline import evaluate_deadline, format_ist
from duplicates import find_earlier_claim_duplicates, find_intra_claim_duplicates
from evidence import generate_claim_pdf_bytes, generate_report_qr_png, verify_report
from features import get_baseline_by_id, get_claim_followups
from i18n import t
from region import REGION_DISCLAIMER, classify_affected_band
from scoring import SCORE_DESIGN_NOTE, classify_trust_band
from ui_theme import render_simulated_payout_banner, section_header, status_badge, timeline
from weather import OPEN_METEO_ATTRIBUTION


def render_status_timeline(claim: dict, lang: str = "en") -> None:
    """Display the vertical stage timeline from stage_history plus overdue pending warning."""
    section_header(t("timeline_title", lang), icon="📅")
    if is_claim_pending_overdue(claim):
        st.error(
            f"⏰ **Pending too long:** This claim has been in **{claim.get('status')}** "
            f"for **{claim.get('hours_in_stage', 0)} hours** (above the configured threshold)."
        )
    history = get_stage_history(int(claim["id"]))
    timeline(claim, history=history)

    if claim.get("request_reason") and str(claim.get("status", "")).lower() in (
        "more photos requested",
        "needs more evidence",
    ):
        st.warning(f"**Officer reason for requesting more evidence:** {claim['request_reason']}")

    if claim.get("escalation_reason"):
        st.info(f"**Escalation reason:** {claim['escalation_reason']}")
    if claim.get("senior_decision"):
        st.success(
            f"**Senior Approver decision:** {claim['senior_decision']} — "
            f"{claim.get('senior_reason') or 'No note'}"
        )


def render_deadline_banner(claim: dict, live_now: bool = False, lang: str = "en") -> None:
    """Render the green/orange/red 72-hour reporting window banner."""
    ref_time = None if live_now else claim.get("created_at")
    info = evaluate_deadline(
        event_date_str=claim.get("event_date", ""),
        reference_utc_str=ref_time,
        event_time_str=claim.get("event_time", ""),
    )
    hours_left = info["hours_remaining"]
    if info["banner_color"] == "green":
        st.success(f"⏱️ {t('deadline_on_time', lang, hours=hours_left)}")
    elif info["banner_color"] == "orange":
        st.warning(f"⏱️ {t('deadline_urgent', lang, hours=max(0.0, hours_left))}")
    else:
        st.error(f"⏱️ {t('deadline_late', lang, hours=abs(hours_left))}")
    st.caption(info["granularity_note"])


def render_ai_and_region_summary(claim: dict, damage_photos: list[dict]) -> None:
    """Display CLIP zero-shot (always visible + override), trained probe, healthy share & affected-area indicator."""
    c1, c2, c3 = st.columns(3)
    with c1:
        ai_dmg = claim.get("ai_damage") or "Unavailable"
        ai_conf = float(claim.get("ai_confidence") or 0.0)
        st.metric("Original CLIP AI", str(ai_dmg).capitalize(), f"{ai_conf:.0%} conf")
    with c2:
        aff = float(claim.get("affected_percent") or 0.0)
        band = classify_affected_band(aff)
        st.metric("Non-Green Area", f"{aff:.1f}%", band)
    with c3:
        healthy = round(max(0.0, 100.0 - aff), 1)
        st.metric("Healthy Green Share", f"{healthy:.1f}%", "Indicator only")

    if claim.get("ai_override_label"):
        st.warning(
            f"✍️ **Officer AI Override:** `{claim['ai_override_label']}` "
            f"(by {claim.get('ai_overridden_by') or 'Officer'}) — Reason: {claim.get('ai_override_reason') or 'N/A'}. "
            f"*(Original AI prediction `{claim.get('ai_damage')}` stays preserved above.)*"
        )

    st.caption(REGION_DISCLAIMER)

    claimed = str(claim.get("claimed_damage", "")).strip().lower()
    ai_lbl = str(claim.get("ai_damage", "")).strip().lower()
    ai_conf = float(claim.get("ai_confidence") or 0.0)
    photo_labels = [p["ai_label"] for p in damage_photos if p.get("ai_label") and p["ai_label"] != "Unavailable"]

    flags: list[str] = []
    if ai_lbl and ai_lbl != "unavailable" and ai_lbl != claimed:
        flags.append(f"AI zero-shot ('{ai_lbl}') disagrees with claimed damage ('{claim.get('claimed_damage')}').")
    if len(set(photo_labels)) > 1:
        flags.append(f"Photos disagree across slots: {dict(pd.Series(photo_labels).value_counts())}.")
    if ai_lbl != "unavailable" and ai_conf < 0.45:
        flags.append(f"Low CLIP confidence ({ai_conf:.0%}).")

    if flags:
        for flag in flags:
            st.warning(flag)
    else:
        st.info("No AI disagreement or low-confidence flags triggered.")


def render_score_breakdown(claim: dict) -> None:
    """Show the 0-100 Evidence Confidence Score and point-by-point table."""
    score = int(claim.get("evidence_score") or 0)
    weather_status_val = claim.get("weather_status")
    band = classify_trust_band(score, weather_status_val)
    weather_capped = score >= 75 and weather_status_val == "Contradicted"
    if band == "High":
        st.success(f"**Evidence Confidence Score: {score}/100 ({band} Trust)**")
    elif band == "Medium":
        st.warning(f"**Evidence Confidence Score: {score}/100 ({band} Trust)**")
    else:
        st.error(f"**Evidence Confidence Score: {score}/100 ({band} Trust)**")
    if weather_capped:
        st.warning(
            "Warning: Weather contradicted: trust band capped at Medium. "
            "Officer should verify the damage location and date before deciding."
        )

    raw_json = claim.get("score_breakdown")
    if raw_json:
        try:
            df = pd.DataFrame(json.loads(raw_json))
            st.dataframe(df, use_container_width=True, hide_index=True)
        except Exception:
            st.caption("Breakdown unavailable.")
    st.caption(SCORE_DESIGN_NOTE)


def render_weather_box(claim: dict) -> None:
    """Display Open-Meteo weather cross-check result and attribution."""
    status = claim.get("weather_status") or "Unavailable"
    note = claim.get("weather_note") or "No weather cross-check recorded."
    if status == "Supported":
        st.success(f"**Weather Check ({status}):** {note}")
    elif status == "Contradicted":
        st.error(f"**Weather Check ({status}):** {note}")
    else:
        st.info(f"**Weather Check ({status}):** {note}")
    st.caption(OPEN_METEO_ATTRIBUTION)


def render_duplicate_table(claim: dict, damage_photos: list[dict]) -> None:
    """Show intra-claim and earlier-claim multi-signal duplicate matches with exact reason strings."""
    slot_hashes = {p["label"]: p["photo_hash"] for p in damage_photos if p.get("photo_hash")}
    slot_images = {}
    for p in damage_photos:
        fp = p.get("file_path") or ""
        if fp and Path(fp).is_file():
            try:
                from PIL import Image

                with Image.open(fp) as im:
                    slot_images[p["label"]] = im.convert("RGB")
            except Exception:
                pass

    intra = find_intra_claim_duplicates(slot_hashes)
    earlier = find_earlier_claim_duplicates(
        slot_hashes=slot_hashes,
        current_claim_id=claim["id"],
        current_created_at=claim["created_at"],
        slot_images=slot_images or None,
        enable_deep_checks=bool(slot_images),
        use_clip=False,  # Keep officer dossier responsive; CLIP cosine runs during submit & full eval
    )
    if not intra and not earlier:
        st.success(
            "No duplicate or manipulated photos detected against earlier claims "
            "(checked dhash, mirror dhash, and ORB+RANSAC crop/flip matching)."
        )
        return

    rows = []
    for item in intra:
        rows.append(
            {
                "Type": item["match_type"],
                "Current Slot": item["slot_a"],
                "Matched Reference": f"Same claim ({item['slot_b']})",
                "Checks Fired & Reason": item.get("reason") or f"dhash (dist={item['distance']})",
            }
        )
    for item in earlier:
        rows.append(
            {
                "Type": item["match_type"],
                "Current Slot": item["current_slot"],
                "Matched Reference": (
                    f"Claim #{item['matched_claim_id']} ({item['matched_slot']}) "
                    f"by {item['matched_farmer']} at {format_ist(item['matched_created_at'])}"
                ),
                "Checks Fired & Reason": item.get("reason") or f"dhash (dist={item['distance']})",
            }
        )
    st.error("Duplicate / reused photo signal detected:")
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def render_photo_gallery(claim_id: int, show_overlays: bool = True, baseline_id: int = 0) -> list[dict]:
    """Render damage photos grouped by round_number, overlays, and before/after baseline comparison."""
    all_damage = get_claim_photos(claim_id, photo_role="damage")
    extra_photos = get_claim_photos(claim_id, photo_role="extra")
    baseline_photos = get_claim_photos(claim_id, photo_role="baseline")

    section_header("Guided Field Photos & Overlays", icon="📷")
    combined = all_damage + extra_photos
    if not combined:
        st.info("No damage photos stored for this claim.")
    else:
        rounds = sorted({int(p.get("round_number") or 1) for p in combined})
        for rnd in rounds:
            rnd_photos = [p for p in combined if int(p.get("round_number") or 1) == rnd]
            if len(rounds) > 1 or rnd > 1:
                st.markdown(f"**Evidence Round {rnd}** ({len(rnd_photos)} photo(s))")
            cols = st.columns(min(3, len(rnd_photos)))
            for idx, photo in enumerate(rnd_photos):
                with cols[idx % len(cols)]:
                    img_path = Path(photo["file_path"])
                    if img_path.is_file():
                        st.image(str(img_path), caption=f"{photo['label']} (R{rnd})", use_container_width=True)
                    else:
                        st.warning(f"Missing file: {photo['label']}")
                    ai_lbl = photo.get("ai_label") or "N/A"
                    ai_conf = float(photo.get("ai_confidence") or 0.0)
                    sha_short = (photo.get("sha256_hash") or "")[:10]
                    st.caption(
                        f"AI: **{ai_lbl}** ({ai_conf:.0%}) | {photo.get('quality_note') or 'OK'} | "
                        f"dhash: `{photo.get('photo_hash') or 'N/A'}`"
                        + (f" | SHA-256: `{sha_short}...`" if sha_short else "")
                    )
                    overlay_path_str = photo.get("overlay_path") or ""
                    if show_overlays and overlay_path_str and Path(overlay_path_str).is_file():
                        st.image(
                            overlay_path_str,
                            caption=f"{photo['label']} — Red/Green Affected-Area Overlay",
                            use_container_width=True,
                        )

    # Storm-Ready linked baseline comparison
    linked_baseline = get_baseline_by_id(baseline_id) if baseline_id else None
    if linked_baseline and linked_baseline.get("photo_paths_list"):
        section_header(f"Storm-Ready Before/After Comparison (Baseline #{baseline_id})", icon="⛈️")
        st.caption(
            f"Baseline captured {format_ist(linked_baseline.get('created_at'))} | "
            f"Forecast rain: {float(linked_baseline.get('forecast_rain_mm') or 0):.1f} mm"
        )
        b_paths = [p for p in linked_baseline["photo_paths_list"] if Path(p).is_file()]
        if b_paths:
            b_cols = st.columns(min(4, len(b_paths)))
            for i, bp in enumerate(b_paths):
                with b_cols[i % len(b_cols)]:
                    st.image(bp, caption=f"Before (Baseline #{baseline_id} #{i + 1})", use_container_width=True)

    if baseline_photos:
        section_header("Inline Baseline ('Before') Healthy Field Photos", icon="🌱")
        b_cols = st.columns(min(5, len(baseline_photos)))
        for idx, b_photo in enumerate(baseline_photos):
            with b_cols[idx % len(b_cols)]:
                if Path(b_photo["file_path"]).is_file():
                    st.image(b_photo["file_path"], caption=b_photo["label"], use_container_width=True)

    return all_damage


def render_payout_summary_card(claim_id: int) -> None:
    """Display current simulated payout record (if any) for a claim."""
    payout = get_claim_payout(claim_id)
    if payout is None:
        return
    section_header("Payout Tracker (SIMULATED)", icon="💰")
    render_simulated_payout_banner()
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(f"**Status:** {status_badge(payout['status'])}", unsafe_allow_html=True)
    with c2:
        st.metric("Approved Amount", f"INR {float(payout.get('approved_amount') or 0):,.2f}")
    with c3:
        masked = mask_account_last4(payout.get("last_four_digits") or "")
        st.write(f"**Bank:** {payout.get('bank_name') or '—'}\n\n`{masked}` ({payout.get('ifsc') or '—'})")
    with c4:
        st.write(
            f"**Simulated Txn ID:** `{payout.get('transaction_ref') or '—'}`\n\n"
            f"**Date:** {format_ist(payout.get('simulated_paid_at')) if payout.get('simulated_paid_at') else '—'}"
        )
    if payout.get("failure_reason"):
        st.error(f"**Payment Failure Reason:** {payout['failure_reason']}")


def render_appeals_summary(claim_id: int) -> None:
    """Display appeal history if the farmer appealed this claim."""
    appeals = get_claim_appeals(claim_id)
    if not appeals:
        return
    section_header("Appeal Record", icon="📣")
    for ap in appeals:
        st.info(
            f"**Appeal #{ap['id']}** — Status: **{ap['status']}** | "
            f"Original decision: {ap['original_decision']} ({ap.get('original_rejection_reason') or 'N/A'})\n\n"
            f"**Farmer appeal reason:** {ap['appeal_reason']}\n\n"
            + (f"**Reviewer decision ({ap.get('reviewer')}):** {ap.get('decision_reason')}" if ap.get("decision_reason") else "*Awaiting Senior Approver review.*")
        )


def render_progression_panel(claim: dict) -> None:
    """Render damage progression chart comparing initial claim and follow-up photos."""
    followups = get_claim_followups(int(claim["id"]))
    if not followups:
        return
    section_header("Damage Progression Over Time", icon="📈")
    points = [
        {
            "Label": f"Day 0 (Initial)",
            "Affected %": float(claim.get("affected_percent") or 0.0),
            "Healthy %": round(max(0.0, 100.0 - float(claim.get("affected_percent") or 0.0)), 1),
            "AI": claim.get("ai_damage") or "N/A",
            "Time (IST)": format_ist(claim.get("created_at")),
        }
    ]
    for i, fu in enumerate(followups, start=1):
        aff = float(fu.get("affected_percent") or 0.0)
        points.append(
            {
                "Label": f"Follow-up #{i}",
                "Affected %": aff,
                "Healthy %": round(max(0.0, 100.0 - aff), 1),
                "AI": fu.get("ai_label") or "N/A",
                "Time (IST)": format_ist(fu.get("created_at")),
            }
        )
    df = pd.DataFrame(points).set_index("Label")
    st.line_chart(df[["Affected %", "Healthy %"]])
    st.dataframe(df.reset_index(), use_container_width=True, hide_index=True)


def render_audit_and_hash_panel(claim_id: int, show_verify_button: bool = True, key_prefix: str = "ev") -> None:
    """Display chronological IST audit trail, SHA-256 verification, QR code, and PDF download."""
    events = get_claim_events(claim_id)
    section_header("Audit Trail & Evidence Report", icon="🔐")
    if events:
        df = pd.DataFrame(
            [
                {
                    "Event ID": ev["id"],
                    "Time (IST)": format_ist(ev["created_at"]),
                    "Actor": ev["actor"],
                    "Action": ev["action"],
                    "Note": ev["note"] or "",
                }
                for ev in events
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)
    else:
        st.info("No audit events recorded yet.")

    if show_verify_button:
        verification = verify_report(claim_id)
        status = verification["status"]
        stored_hash = verification.get("stored_hash") or ""
        c_left, c_right = st.columns([3, 1])
        with c_left:
            if status == "Genuine":
                st.success(f"**Evidence Snapshot Hash (v2): {status}** (`{stored_hash[:24]}...`)")
            elif status == "Changed":
                st.error(
                    f"**Evidence Snapshot Hash (v2): {status}** — stored `{stored_hash[:14]}...` "
                    f"!= recomputed `{(verification['recomputed_hash'] or '')[:14]}...`"
                )
            else:
                st.warning("**Evidence Snapshot Hash: Not found**")
            chain_hash = verification.get("workflow_chain_hash") or ""
            if chain_hash:
                st.caption(f"Workflow Audit Trail Chain (separate from evidence hash): `{chain_hash[:24]}...`")
            st.caption(verification["limit_note"])

            # Download Report (PDF) button for farmer, officer, insurer
            pdf_key = f"{key_prefix}_pdf_bytes_{claim_id}"
            if st.button(f"📄 Prepare Downloadable PDF Report (Claim #{claim_id})", key=f"{key_prefix}_prep_pdf_{claim_id}"):
                with st.spinner("Generating tamper-evident PDF with QR code..."):
                    st.session_state[pdf_key] = generate_claim_pdf_bytes(claim_id)
            if st.session_state.get(pdf_key):
                st.download_button(
                    label=f"⬇️ Download Report (Claim #{claim_id} PDF)",
                    data=st.session_state[pdf_key],
                    file_name=f"harvestproof_claim_{claim_id}_report.pdf",
                    mime="application/pdf",
                    key=f"{key_prefix}_dl_pdf_{claim_id}",
                    type="primary",
                )
        with c_right:
            if stored_hash:
                qr_png = generate_report_qr_png(claim_id, stored_hash)
                st.image(qr_png, caption=f"Claim #{claim_id} QR", width=130)


def render_full_claim_evidence(claim: dict, lang: str = "en", key_prefix: str = "dossier") -> None:
    """Render complete evidence dossier for a single claim (shared by all roles)."""
    render_status_timeline(claim, lang=lang)
    render_deadline_banner(claim, live_now=False, lang=lang)
    render_payout_summary_card(int(claim["id"]))
    damage_photos = render_photo_gallery(
        int(claim["id"]),
        show_overlays=True,
        baseline_id=int(claim.get("baseline_id") or 0),
    )
    st.divider()
    render_ai_and_region_summary(claim, damage_photos)
    render_progression_panel(claim)
    render_appeals_summary(int(claim["id"]))
    st.divider()
    col_score, col_weather = st.columns([1.25, 1.0])
    with col_score:
        render_score_breakdown(claim)
    with col_weather:
        render_weather_box(claim)
        render_duplicate_table(claim, damage_photos)
    st.divider()
    render_audit_and_hash_panel(int(claim["id"]), show_verify_button=True, key_prefix=key_prefix)
