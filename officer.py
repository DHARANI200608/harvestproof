"""Officer verification dashboard: duplicate-first triage, pending flags, AI override, map, analytics, eval."""

import pandas as pd
import streamlit as st

from alerts import CLUSTER_WINDOW_DAYS, VILLAGE_CLUSTER_THRESHOLD, get_village_cluster_alerts
from claims_db import (
    OFFICER_ACTIONS,
    get_distinct_villages,
    get_officer_claims,
    record_ai_override,
    record_officer_decision,
    start_officer_review,
)
from database import add_audit_log, add_claim_event, get_claim_events
from deadline import format_ist, utc_now_iso
from eval_page import render_eval_50_page
from farmer_checks import render_full_claim_evidence
from i18n import t
from ui_theme import render_metric_row, section_header

STATUS_OPTIONS = [
    "All",
    "Submitted",
    "AI Checked",
    "OFFICER REVIEW",
    "More Photos Requested",
    "NEEDS MORE EVIDENCE",
    "Officer Verified",
    "FORWARDED TO INSURER",
    "Officer Rejected",
    "ESCALATED TO SENIOR",
    "Insurer Accepted",
    "Insurer Rejected",
    "Insurer Need More Info",
    "AMOUNT ENTERED",
    "PAYMENT INITIATED",
    "PAID",
    "PAYMENT FAILED",
    "CLOSED",
    "APPEAL REQUESTED",
]

OVERRIDE_LABELS = ("healthy", "flood", "drought", "pest", "inconclusive")


@st.fragment(run_every=30)
def _render_live_cluster_and_queue(village_filter: str, status_filter: str, trust_filter: str) -> list[dict]:
    """Auto-refreshing (30s) cluster alert banner and triage claims table with Pending Too Long flags."""
    clusters = get_village_cluster_alerts()
    if clusters:
        cluster_names = ", ".join(f"{c['village']} ({c['claim_count']} claims)" for c in clusters)
        st.error(
            f"🚨 **Village Cluster Alert:** {cluster_names} reached >= {VILLAGE_CLUSTER_THRESHOLD} "
            f"claims within {CLUSTER_WINDOW_DAYS} days — possible localized disaster area."
        )

    claims = get_officer_claims(
        village_filter=village_filter,
        status_filter=status_filter,
        trust_filter=trust_filter,
    )
    overdue_cnt = sum(1 for c in claims if c.get("is_pending_overdue"))
    dup_cnt = sum(1 for c in claims if int(c.get("duplicate_count") or 0) > 0)
    render_metric_row(
        [
            ("Queue Claims", str(len(claims)), "Filtered view", "leaf"),
            ("Duplicate Flagged", str(dup_cnt), "Sorted to top", "gold"),
            ("Pending Too Long", str(overdue_cnt), "Past alert hours", "danger" if overdue_cnt else "leaf"),
        ]
    )

    st.caption("Triage order: Duplicate-flagged claims first, then lowest Evidence Confidence Score (auto-refreshes every 30s).")
    if not claims:
        st.info("No claims match the selected filters.")
        return []

    table_rows = [
        {
            "ID": c["id"],
            "Farmer": c["farmer_name"],
            "Village": c["village"],
            "Crop": c["crop"],
            "Claimed": c["claimed_damage"],
            "AI": c.get("ai_damage") or "N/A",
            "Override": c.get("ai_override_label") or "",
            "Dups": int(c.get("duplicate_count") or 0),
            "Score": int(c.get("evidence_score") or 0),
            "Trust": f"{c['trust_band']} (capped)" if c.get("trust_band_capped") else c["trust_band"],
            "Healthy %": round(max(0.0, 100.0 - float(c.get("affected_percent") or 0.0)), 1),
            "Weather": c.get("weather_status") or "N/A",
            "Status": c["status"],
            "Pending Flag": f"⏰ Pending too long ({c['hours_in_stage']}h)" if c.get("is_pending_overdue") else "OK",
            "Submitted (IST)": format_ist(c["created_at"]),
        }
        for c in claims
    ]
    st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)
    return claims


WEATHER_FLAG_SHORT = {
    "FIELD_VISIT": "Field visit needed",
    "ASK_FARMER": "Asked farmer to explain",
    "VERIFIED": "Verified, weather explained",
}


def _get_weather_flag_copy(claimed_damage: str) -> tuple[str, str, dict[str, str]]:
    """Return damage-appropriate subtitle, warning, and action options for a Contradicted weather flag."""
    dmg = (claimed_damage or "").strip().lower()
    if dmg == "drought":
        subtitle = (
            "30-day rainfall at the claim location looks higher than the drought threshold. "
            "This does NOT reject the claim."
        )
        warning = (
            "Drought damage can still happen when earlier dry spells stressed the crop, rain fell after the damage, "
            "irrigation failed, or gridded weather data differs from local field conditions "
            "(or the claim coordinates may be wrong). Choose what you did and record the reason."
        )
        verified_label = "Verified: weather explained (earlier dry spell / irrigation loss / post-damage rain / other)"
    elif dmg == "flood":
        subtitle = (
            "7-day rainfall at the claim location looks low for this damage type. "
            "This does NOT reject the claim."
        )
        warning = (
            "Flood can also come from dam release or river overflow with little local rain, "
            "and the claim coordinates may be wrong. Choose what you did and record the reason."
        )
        verified_label = "Verified: weather explained (dam release / river overflow / other)"
    else:
        subtitle = (
            "Rainfall data at the claim location disagrees with this damage type. "
            "This does NOT reject the claim."
        )
        warning = (
            "Gridded weather data can disagree with local field conditions, and the claim coordinates may be wrong. "
            "Choose what you did and record the reason."
        )
        verified_label = "Verified: weather explained (local condition / coordinate issue / other)"

    options = {
        "Field visit needed": "FIELD_VISIT",
        "Ask farmer to explain (sends the claim back as Needs More Evidence)": "ASK_FARMER",
        verified_label: "VERIFIED",
    }
    return subtitle, warning, options


def _render_weather_flag_box(claim: dict, user: dict) -> None:
    """Weather mismatch never auto-rejects a claim. The officer records what they did and why."""
    if (claim.get("weather_status") or "") != "Contradicted":
        return
    cid = int(claim["id"])
    subtitle, warning_text, options = _get_weather_flag_copy(claim.get("claimed_damage") or "")
    section_header("Weather Flag - Officer Review", subtitle, "\u26a0\ufe0f")
    weather_note = (claim.get("weather_note") or "").strip()
    if weather_note:
        warning_text = f"**Recorded check:** {weather_note}\n\n{warning_text}"
    st.warning(warning_text)
    past = [e for e in get_claim_events(cid) if str(e.get("action", "")).startswith("Weather flag")]
    for ev in past:
        st.info(f"{format_ist(ev['created_at'])} | {ev['actor']} | {ev['action']}: {ev.get('note') or ''}")
    if int(claim.get("final_decision_locked") or 0) == 1:
        return
    choice = st.radio("Weather flag action", options=list(options.keys()), key=f"wf_choice_{cid}")
    reason = st.text_input("Reason / what you found (mandatory)", key=f"wf_reason_{cid}")
    if st.button("Save weather flag review", key=f"wf_btn_{cid}"):
        if not reason.strip():
            st.error("Please enter a reason.")
            return
        code = options[choice]
        if code == "ASK_FARMER":
            ok, msg = record_officer_decision(
                cid,
                user["name"],
                "NEEDS MORE EVIDENCE",
                f"Weather flag: {reason.strip()}",
                claim.get("officer_observations") or "",
                actor_user_id=user["id"],
            )
            if not ok:
                st.error(msg)
                return
        add_claim_event(
            cid,
            f"Officer: {user['name']}",
            f"Weather flag - {WEATHER_FLAG_SHORT[code]}",
            reason.strip(),
            utc_now_iso(),
        )
        add_audit_log(
            user["name"],
            user["role"],
            "WEATHER_FLAG_REVIEWED",
            "claims",
            cid,
            f"{WEATHER_FLAG_SHORT[code]}: {reason.strip()}",
        )
        st.success("Weather flag review saved.")
        st.rerun()


def render_officer_portal(user: dict, section: str, lang: str = "en") -> None:
    """Render Officer Verification Console across Queue, Map & Clusters, Analytics, and 50-Claim Eval."""
    section_header(t("officer_title", lang), "Inspect evidence, request more photos, override AI with reason, or forward to insurer.", "🔍")

    if section == "Verification Queue":
        f1, f2, f3 = st.columns(3)
        with f1:
            villages = ["All"] + get_distinct_villages()
            village_filter = st.selectbox("Filter by Village", options=villages)
        with f2:
            status_filter = st.selectbox("Filter by Status", options=STATUS_OPTIONS)
        with f3:
            trust_filter = st.selectbox("Filter by Trust Level", options=["All", "Low", "Medium", "High"])

        claims = _render_live_cluster_and_queue(village_filter, status_filter, trust_filter)
        if not claims:
            return

        st.divider()
        claim_labels = {
            c["id"]: (
                f"#{c['id']} — {c['farmer_name']} | {c['village']} | {c['crop']} ({c['claimed_damage']}) "
                f"| {c['status']} | Score {c.get('evidence_score') or 0}/100"
            )
            for c in claims
        }
        selected_id = st.selectbox(
            "Select Claim to Inspect & Verify",
            options=list(claim_labels.keys()),
            format_func=lambda cid: claim_labels[cid],
        )
        selected_claim = next(c for c in claims if c["id"] == selected_id)

        st.write(
            f"**Farmer:** {selected_claim['farmer_name']} ({selected_claim['farmer_phone']}) | "
            f"**Area:** {selected_claim.get('area_acres') or 0:.2f} acres | "
            f"**Coords:** {selected_claim.get('latitude')}, {selected_claim.get('longitude')} | "
            f"**Damage Date:** {selected_claim.get('event_date')}"
        )
        if selected_claim.get("description"):
            st.info(f"**Farmer Note:** {selected_claim['description']}")

        render_full_claim_evidence(selected_claim, lang=lang, key_prefix="officer")
        _render_weather_flag_box(selected_claim, user)

        st.divider()
        # Officer AI Override (original AI prediction ALWAYS stays visible!)
        with st.expander("✍️ Override AI Label (with mandatory reason — original AI result stays preserved)"):
            cur_ai = selected_claim.get("ai_damage") or "Unavailable"
            st.caption(f"Original CLIP AI result: **{cur_ai}** ({float(selected_claim.get('ai_confidence') or 0):.0%})")
            ov_label = st.selectbox("Corrected Label", options=OVERRIDE_LABELS, key=f"ov_lbl_{selected_id}")
            ov_reason = st.text_input("Reason for AI override (mandatory)", key=f"ov_rsn_{selected_id}")
            if st.button("Save AI Override", key=f"ov_btn_{selected_id}"):
                ok, msg = record_ai_override(selected_id, user["name"], user["role"], ov_label, ov_reason, actor_user_id=user["id"])
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()

        st.divider()
        section_header("Officer Verification Decision", "Every stage change is logged to stage_history, claim_events, and audit_log.", "📝")
        if int(selected_claim.get("final_decision_locked") or 0) == 1:
            st.warning("This claim already has a locked final Insurer decision and cannot be modified.")
            return

        observations = st.text_area(
            "Officer Observations",
            value=selected_claim.get("officer_observations") or "",
            key=f"officer_obs_{selected_id}",
        )
        reason_note = st.text_area(
            "Decision / Request Reason (mandatory for 'Request More Evidence')",
            key=f"officer_note_{selected_id}",
        )

        b0, b1, b2, b3 = st.columns(4)
        with b0:
            if st.button("Start Officer Review", use_container_width=True, key=f"off_start_{selected_id}"):
                ok, msg = start_officer_review(selected_id, user["name"], actor_user_id=user["id"])
                st.info(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
        with b1:
            if st.button("Forward to Insurer", type="primary", use_container_width=True, key=f"off_app_{selected_id}"):
                ok, msg = record_officer_decision(
                    selected_id, user["name"], OFFICER_ACTIONS["Approve (Officer Verified)"], reason_note, observations, actor_user_id=user["id"]
                )
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
        with b2:
            if st.button("Request More Evidence", use_container_width=True, key=f"off_req_{selected_id}"):
                ok, msg = record_officer_decision(
                    selected_id, user["name"], "NEEDS MORE EVIDENCE", reason_note, observations, actor_user_id=user["id"]
                )
                st.warning(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
        with b3:
            if st.button("Reject Claim", use_container_width=True, key=f"off_rej_{selected_id}"):
                ok, msg = record_officer_decision(
                    selected_id, user["name"], OFFICER_ACTIONS["Reject"], reason_note, observations, actor_user_id=user["id"]
                )
                st.error(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()

    elif section == "Field Map & Clusters":
        section_header("Field Locations & Village Cluster Alerts", icon="🗺️")
        clusters = get_village_cluster_alerts()
        if clusters:
            st.error("Potential Disaster Area Clusters (>= 3 claims in 3 days):")
            st.dataframe(pd.DataFrame(clusters), use_container_width=True, hide_index=True)
        else:
            st.info("No village claim clusters currently exceed the 3-day threshold.")

        all_claims = get_officer_claims()
        map_points = [
            {"lat": float(c["latitude"]), "lon": float(c["longitude"])}
            for c in all_claims
            if c.get("latitude") is not None and c.get("longitude") is not None
        ]
        if map_points:
            st.map(pd.DataFrame(map_points))
        else:
            st.info("No claim coordinates available to plot yet.")

    elif section == "Analytics":
        section_header("Claim Analytics (Live Database Counts)", icon="📊")
        all_claims = get_officer_claims()
        if not all_claims:
            st.info("No claims in the database yet.")
            return
        df = pd.DataFrame(all_claims)
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Claims by Status**")
            st.bar_chart(df["status"].value_counts())
        with c2:
            st.markdown("**Claims by Trust Band**")
            st.bar_chart(df["trust_band"].value_counts())
        c3, c4 = st.columns(2)
        with c3:
            st.markdown("**Claims by Claimed Damage Type**")
            st.bar_chart(df["claimed_damage"].value_counts())
        with c4:
            st.markdown("**Claims by Weather Check**")
            st.bar_chart(df["weather_status"].fillna("Unavailable").value_counts())

    else:
        render_eval_50_page()
