"""Insurer decision desk: verified claims, locked decisions, escalation, and simulated payouts."""

import pandas as pd
import streamlit as st

from claims_db import (
    APPROVED_STATUSES,
    INSURER_ACTIONS,
    get_all_payouts,
    get_claim_payout,
    get_farmer_bank_profile,
    get_insurer_claims,
    initiate_simulated_payment,
    mask_account_last4,
    record_insurer_decision,
    set_approved_payout_amount,
)
from database import get_config_value
from deadline import format_ist
from evidence import generate_claim_pdf_bytes, verify_report
from farmer_checks import render_full_claim_evidence
from i18n import t
from ui_theme import render_metric_row, render_simulated_payout_banner, section_header

INSURER_FILTER_OPTIONS = [
    "All",
    "Officer Verified",
    "FORWARDED TO INSURER",
    "ESCALATED TO SENIOR",
    "RETURNED FOR REVIEW",
    "Insurer Accepted",
    "Insurer Rejected",
    "Insurer Need More Info",
    "AMOUNT ENTERED",
    "PAYMENT INITIATED",
    "PAID",
    "PAYMENT FAILED",
    "CLOSED",
    "APPEAL RECONSIDERED",
]


def render_insurer_portal(user: dict, section: str, lang: str = "en") -> None:
    """Render the Insurer Decision Desk, Simulated Payout Tracker, Ledger, and Hash Check."""
    section_header(t("insurer_title", lang), "Approve/reject verified claims, auto-escalate high values, and track simulated payouts.", "🏦")

    all_claims = get_insurer_claims(status_filter="All")
    overdue_cnt = sum(1 for c in all_claims if c.get("is_pending_overdue"))
    locked_cnt = sum(1 for c in all_claims if int(c.get("final_decision_locked") or 0) == 1)
    esc_cnt = sum(1 for c in all_claims if c["status"] == "ESCALATED TO SENIOR")

    render_metric_row(
        [
            ("Visible Claims", str(len(all_claims)), "Verified / decided", "leaf"),
            ("Locked Final", str(locked_cnt), "Immutable decisions", "gold"),
            ("Escalated", str(esc_cnt), "At Senior Approver", "soil"),
            ("Pending Too Long", str(overdue_cnt), "Past alert hours", "danger" if overdue_cnt else "leaf"),
        ]
    )

    if section == "Verified Claims":
        status_filter = st.selectbox("Filter by Status", options=INSURER_FILTER_OPTIONS)
        claims = get_insurer_claims(status_filter=status_filter)
        if not claims:
            st.info(
                "No Officer-Verified or insurer-decided claims match this filter yet. "
                "Claims appear here only after an Agriculture Officer verifies them."
            )
            return

        rows = [
            {
                "ID": c["id"],
                "Farmer": c["farmer_name"],
                "Village": c["village"],
                "Crop": c["crop"],
                "Score": int(c.get("evidence_score") or 0),
                "Trust": f"{c['trust_band']} (capped)" if c.get("trust_band_capped") else c["trust_band"],
                "Approved INR": float(c.get("approved_amount") or 0),
                "Status": c["status"],
                "Locked": "Yes" if int(c.get("final_decision_locked") or 0) == 1 else "No",
                "Pending Flag": f"⏰ Pending too long ({c['hours_in_stage']}h)" if c.get("is_pending_overdue") else "OK",
                "Submitted (IST)": format_ist(c["created_at"]),
            }
            for c in claims
        ]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        st.divider()
        labels = {
            c["id"]: f"#{c['id']} — {c['farmer_name']} | {c['village']} | {c['crop']} ({c['claimed_damage']}) | {c['status']}"
            for c in claims
        }
        selected_id = st.selectbox("Select Verified Claim", options=list(labels.keys()), format_func=lambda cid: labels[cid])
        selected_claim = next(c for c in claims if c["id"] == selected_id)

        render_full_claim_evidence(selected_claim, lang=lang, key_prefix="insurer")

        st.divider()
        section_header("Final Insurer Decision", "Decisions at or above escalation threshold route to Senior Approver automatically.", "⚖️")
        threshold = get_config_value("escalation_amount_threshold", "50000")
        st.caption(f"Current auto-escalation threshold: **INR {threshold}** (configured by Admin).")

        if int(selected_claim.get("final_decision_locked") or 0) == 1:
            st.success(f"Final decision recorded and locked: **{selected_claim['status']}**. Locked decisions cannot be edited.")
        else:
            approved_amt = st.number_input(
                "Approved Compensation Amount (INR)",
                min_value=0.0,
                max_value=5000000.0,
                value=float(selected_claim.get("approved_amount") or 15000.0),
                step=1000.0,
                key=f"ins_amt_{selected_id}",
            )
            note = st.text_area("Insurer Decision / Rejection Reason (mandatory when rejecting)", key=f"ins_note_{selected_id}")
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                if st.button("✅ Accept Claim", type="primary", use_container_width=True, key=f"ins_acc_{selected_id}"):
                    ok, msg = record_insurer_decision(
                        selected_id, user["name"], INSURER_ACTIONS["Accept Claim"], note, approved_amount=approved_amt, actor_user_id=user["id"]
                    )
                    st.success(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()
            with c2:
                if st.button("⚖️ Escalate to Senior", use_container_width=True, key=f"ins_esc_{selected_id}"):
                    ok, msg = record_insurer_decision(
                        selected_id, user["name"], "ESCALATED TO SENIOR", note, approved_amount=approved_amt, escalate=True, escalation_reason=note, actor_user_id=user["id"]
                    )
                    st.info(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()
            with c3:
                if st.button("❓ Need More Info", use_container_width=True, key=f"ins_info_{selected_id}"):
                    ok, msg = record_insurer_decision(
                        selected_id, user["name"], INSURER_ACTIONS["Need More Info"], note, actor_user_id=user["id"]
                    )
                    st.warning(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()
            with c4:
                if st.button("✖️ Reject Claim", use_container_width=True, key=f"ins_rej_{selected_id}"):
                    ok, msg = record_insurer_decision(
                        selected_id, user["name"], INSURER_ACTIONS["Reject Claim"], note, actor_user_id=user["id"]
                    )
                    st.error(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()

    elif section == "Simulated Payouts":
        section_header("Simulated Payout Desk", "Enter amount, initiate payment, or simulate a failure for retry testing.", "💰")
        render_simulated_payout_banner()

        approved_claims = [c for c in all_claims if c["status"] in APPROVED_STATUSES]
        if not approved_claims:
            st.info("No approved claims available for payout yet.")
        else:
            cid = st.selectbox(
                "Select Approved Claim for Payout",
                options=[c["id"] for c in approved_claims],
                format_func=lambda x: next(
                    f"#{c['id']} — {c['farmer_name']} ({c['status']}, INR {float(c.get('approved_amount') or 0):,.0f})"
                    for c in approved_claims if c["id"] == x
                ),
            )
            claim = next(c for c in approved_claims if c["id"] == cid)
            bank = get_farmer_bank_profile(int(claim["farmer_id"]))
            if bank:
                st.success(f"Farmer masked bank: **{bank['bank_name']}** | `{bank['ifsc']}` | `{mask_account_last4(bank['last_four_digits'])}`")
            else:
                st.warning("Farmer has NOT saved masked bank details yet. Payment cannot be initiated until they do.")

            payout = get_claim_payout(cid)
            amt_default = float((payout or {}).get("approved_amount") or claim.get("approved_amount") or 15000.0)
            amt = st.number_input("Approved Payout Amount (INR)", min_value=1.0, max_value=5000000.0, value=max(1.0, amt_default), step=500.0)

            b1, b2, b3 = st.columns(3)
            with b1:
                if st.button("1. Save Approved Amount", use_container_width=True):
                    ok, msg = set_approved_payout_amount(cid, user["name"], amt, actor_user_id=user["id"])
                    st.success(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()
            with b2:
                if st.button("2. Initiate & Mark PAID (Sim)", type="primary", use_container_width=True):
                    ok, msg = initiate_simulated_payment(cid, user["name"], simulate_failure=False, actor_user_id=user["id"])
                    st.success(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()
            fail_reason = st.text_input("Failure reason (if simulating failure)", value="IFSC / bank detail mismatch (simulated)")
            with b3:
                if st.button("Simulate Payment FAILED", use_container_width=True):
                    ok, msg = initiate_simulated_payment(cid, user["name"], simulate_failure=True, failure_reason=fail_reason, actor_user_id=user["id"])
                    st.warning(msg) if ok else st.error(msg)
                    if ok:
                        st.rerun()

        st.divider()
        st.markdown("#### All Simulated Payout Records")
        payouts = get_all_payouts()
        if payouts:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Claim ID": p["claim_id"],
                            "Farmer": p["farmer_name"],
                            "Amount INR": p["approved_amount"],
                            "Status": p["status"],
                            "Masked Bank": mask_account_last4(p.get("last_four_digits") or ""),
                            "Txn Ref": p.get("transaction_ref") or "—",
                            "Paid At (IST)": format_ist(p.get("simulated_paid_at")) if p.get("simulated_paid_at") else "—",
                        }
                        for p in payouts
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )
        else:
            st.info("No payout records created yet.")

    elif section == "Decision Ledger":
        section_header("Locked Decision Ledger", icon="📒")
        decided = [c for c in all_claims if int(c.get("final_decision_locked") or 0) == 1]
        if not decided:
            st.info("No locked insurer decisions recorded yet.")
            return
        ledger = [
            {
                "Claim ID": c["id"],
                "Farmer": c["farmer_name"],
                "Village": c["village"],
                "Crop": c["crop"],
                "Damage": c["claimed_damage"],
                "Approved INR": float(c.get("approved_amount") or 0),
                "Score": int(c.get("evidence_score") or 0),
                "Final Decision": c["status"],
                "Submitted (IST)": format_ist(c["created_at"]),
            }
            for c in decided
        ]
        st.dataframe(pd.DataFrame(ledger), use_container_width=True, hide_index=True)

    else:
        section_header("Tamper-Evident SHA-256 Report Hash Check", icon="🔐")
        if not all_claims:
            st.info("No Officer-Verified claims available to verify yet.")
            return
        cid = st.selectbox("Select Claim ID", options=[c["id"] for c in all_claims])
        res = verify_report(cid)
        if res["status"] == "Genuine":
            st.success(f"Report #{cid}: **Genuine** (`{res['stored_hash']}`)")
        elif res["status"] == "Changed":
            st.error(f"Report #{cid}: **Changed** — stored `{res['stored_hash']}` vs recomputed `{res['recomputed_hash']}`")
        else:
            st.warning(f"Report #{cid}: **Not found**")
        st.caption(f"Issued by: {res['issued_by']} at {format_ist(res['issued_at'])}")
        st.caption(res["limit_note"])
        pdf_bytes = generate_claim_pdf_bytes(cid)
        if pdf_bytes:
            st.download_button(
                f"⬇️ Download Report PDF (Claim #{cid})",
                data=pdf_bytes,
                file_name=f"harvestproof_claim_{cid}_report.pdf",
                mime="application/pdf",
                type="primary",
            )
