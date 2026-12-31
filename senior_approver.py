"""Senior Insurance Approver portal: high-value escalations, disputed appeals, and final review."""

import pandas as pd
import streamlit as st

from claims_db import (
    SENIOR_ACTIONS,
    get_all_appeals,
    get_pending_claims_over_threshold,
    get_senior_approver_claims,
    record_senior_decision,
    review_claim_appeal,
)
from deadline import format_ist
from farmer_checks import render_full_claim_evidence
from ui_theme import render_metric_row, section_header


def render_senior_approver_portal(user: dict, section: str, lang: str = "en") -> None:
    """Render Senior Insurance Approver workspace for escalations, appeals, and pending alerts."""
    escalated = get_senior_approver_claims()
    appeals = get_all_appeals()
    overdue = get_pending_claims_over_threshold()

    render_metric_row(
        [
            ("Escalated Claims", str(len(escalated)), "High-value / disputed", "gold"),
            ("Appeals Pending", str(sum(1 for a in appeals if a["status"] == "APPEAL REQUESTED")), "Farmer disputes", "soil"),
            ("Pending Too Long", str(len(overdue)), "Over alert hours", "danger" if overdue else "leaf"),
        ]
    )

    if section == "Escalations":
        section_header("Escalated High-Value & Disputed Claims", "Review claims routed by escalation threshold or insurer.", "⚖️")
        if not escalated:
            st.info("No claims are currently escalated to the Senior Approver.")
            return

        df = pd.DataFrame(
            [
                {
                    "ID": c["id"],
                    "Farmer": c["farmer_name"],
                    "Village": c["village"],
                    "Crop": c["crop"],
                    "Approved INR": c.get("approved_amount") or 0,
                    "Score": int(c.get("evidence_score") or 0),
                    "Trust": f"{c['trust_band']} (capped)" if c.get("trust_band_capped") else c["trust_band"],
                    "Status": c["status"],
                    "Escalation Reason": c.get("escalation_reason") or "",
                    "Hours in Stage": c.get("hours_in_stage", 0),
                }
                for c in escalated
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        selected_id = st.selectbox(
            "Select Escalated Claim",
            options=[c["id"] for c in escalated],
            format_func=lambda cid: next(
                f"#{c['id']} — {c['farmer_name']} | {c['status']} | INR {float(c.get('approved_amount') or 0):,.0f}"
                for c in escalated if c["id"] == cid
            ),
        )
        claim = next(c for c in escalated if c["id"] == selected_id)
        render_full_claim_evidence(claim, lang=lang, key_prefix="senior")

        st.divider()
        section_header("Senior Approver Decision", "A clear reason is mandatory for every senior decision.", "📝")
        reason = st.text_area("Senior Decision Reason (mandatory)", key=f"sr_reason_{selected_id}")
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("✅ Approve Claim", type="primary", use_container_width=True, key=f"sr_app_{selected_id}"):
                ok, msg = record_senior_decision(selected_id, user["name"], SENIOR_ACTIONS["Approve Claim"], reason, actor_user_id=user["id"])
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
        with b2:
            if st.button("↩️ Return for Review", use_container_width=True, key=f"sr_ret_{selected_id}"):
                ok, msg = record_senior_decision(selected_id, user["name"], SENIOR_ACTIONS["Return for Review"], reason, actor_user_id=user["id"])
                st.warning(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
        with b3:
            if st.button("✖️ Reject Claim", use_container_width=True, key=f"sr_rej_{selected_id}"):
                ok, msg = record_senior_decision(selected_id, user["name"], SENIOR_ACTIONS["Reject Claim"], reason, actor_user_id=user["id"])
                st.error(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()

    elif section == "Appeals":
        section_header("Farmer Appeals Review", "Original rejection reason is always preserved in the audit trail.", "📣")
        if not appeals:
            st.info("No farmer appeals have been submitted yet.")
            return

        df = pd.DataFrame(
            [
                {
                    "Appeal ID": a["id"],
                    "Claim ID": a["claim_id"],
                    "Farmer": a["farmer_name"],
                    "Original Decision": a["original_decision"],
                    "Status": a["status"],
                    "Appeal Reason": a["appeal_reason"],
                    "Submitted (IST)": format_ist(a["created_at"]),
                }
                for a in appeals
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)

        open_appeals = [a for a in appeals if a["status"] == "APPEAL REQUESTED"]
        if not open_appeals:
            st.success("All submitted appeals have been reviewed.")
            return

        ap_id = st.selectbox(
            "Select Appeal to Decide",
            options=[a["id"] for a in open_appeals],
            format_func=lambda aid: next(
                f"Appeal #{a['id']} — Claim #{a['claim_id']} ({a['farmer_name']})" for a in open_appeals if a["id"] == aid
            ),
        )
        ap = next(a for a in open_appeals if a["id"] == ap_id)
        st.warning(
            f"**Original rejection:** {ap['original_decision']} — {ap.get('original_rejection_reason') or 'No reason stored'}\n\n"
            f"**Farmer's appeal reason:** {ap['appeal_reason']}"
        )
        dec_reason = st.text_area("Decision Reason (mandatory)", key=f"ap_dec_reason_{ap_id}")
        c1, c2 = st.columns(2)
        with c1:
            if st.button("♻️ Reconsider (Send back to Insurer)", type="primary", use_container_width=True, key=f"ap_rec_{ap_id}"):
                ok, msg = review_claim_appeal(ap_id, user["name"], user["role"], "RECONSIDERED", dec_reason, actor_user_id=user["id"])
                st.success(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()
        with c2:
            if st.button("🔒 Uphold Original Rejection", use_container_width=True, key=f"ap_uph_{ap_id}"):
                ok, msg = review_claim_appeal(ap_id, user["name"], user["role"], "UPHELD", dec_reason, actor_user_id=user["id"])
                st.warning(msg) if ok else st.error(msg)
                if ok:
                    st.rerun()

    else:
        section_header("Pending Too Long Monitor", "Claims exceeding configurable pending_alert_hours.", "⏰")
        if not overdue:
            st.success("No active claims are currently past the pending threshold.")
            return
        df = pd.DataFrame(
            [
                {
                    "ID": c["id"],
                    "Farmer": c["farmer_name"],
                    "Village": c["village"],
                    "Status": c["status"],
                    "Hours in Stage": c["hours_in_stage"],
                    "Assigned Officer": c.get("assigned_officer") or "Unassigned",
                }
                for c in overdue
            ]
        )
        st.dataframe(df, use_container_width=True, hide_index=True)
