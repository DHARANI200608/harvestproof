"""Lifecycle state machine, Officer/Insurer/Senior workflows, payouts, appeals, and notifications."""

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from database import (
    add_audit_log,
    add_notification,
    add_stage_history,
    get_config_value,
    get_connection,
)
from deadline import parse_utc, utc_now_iso
from evidence import log_and_seal_event
from scoring import classify_trust_band

# Preserve existing status strings alongside full Module A-D lifecycle states.
INSURER_VISIBLE_STATUSES = (
    "Officer Verified",
    "FORWARDED TO INSURER",
    "INSURER REVIEW",
    "ESCALATED TO SENIOR",
    "RETURNED FOR REVIEW",
    "Insurer Accepted",
    "APPROVED",
    "Insurer Rejected",
    "REJECTED",
    "Insurer Need More Info",
    "AMOUNT ENTERED",
    "PAYMENT INITIATED",
    "PAID",
    "PAYMENT FAILED",
    "FARMER CONFIRMS RECEIPT",
    "CLOSED",
    "APPEAL REQUESTED",
    "APPEAL REVIEW",
    "APPEAL UPHELD",
    "APPEAL RECONSIDERED",
)

APPROVED_STATUSES = ("Insurer Accepted", "APPROVED", "AMOUNT ENTERED", "PAYMENT INITIATED", "PAID", "PAYMENT FAILED", "FARMER CONFIRMS RECEIPT", "CLOSED")
REJECTED_STATUSES = ("Officer Rejected", "Insurer Rejected", "REJECTED")
TERMINAL_STATUSES = ("CLOSED", "APPEAL UPHELD", "Officer Rejected", "Insurer Rejected", "REJECTED")
NEEDS_EVIDENCE_STATUSES = ("More Photos Requested", "NEEDS MORE EVIDENCE")
FORWARDED_READY_STATUSES = ("Officer Verified", "FORWARDED TO INSURER", "INSURER REVIEW", "RETURNED FOR REVIEW", "APPEAL RECONSIDERED")

OFFICER_ACTIONS = {
    "Approve (Officer Verified)": "Officer Verified",
    "Reject": "Officer Rejected",
    "Request More Photos": "More Photos Requested",
}

INSURER_ACTIONS = {
    "Accept Claim": "Insurer Accepted",
    "Reject Claim": "Insurer Rejected",
    "Need More Info": "Insurer Need More Info",
}

SENIOR_ACTIONS = {
    "Approve Claim": "APPROVE",
    "Return for Review": "RETURN_FOR_REVIEW",
    "Reject Claim": "REJECT",
}


def _notify_role(role: str, title: str, message: str, claim_id: Optional[int] = None) -> None:
    """Create in-app notifications for all active users with the given role."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id FROM users WHERE role = ? AND COALESCE(is_active, 1) = 1;",
            (role,),
        ).fetchall()
    for row in rows:
        add_notification(user_id=int(row["id"]), title=title, message=message, claim_id=claim_id)


def _fetch_claim_core(claim_id: int) -> Optional[dict]:
    """Fetch a raw claim row as a dictionary."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM claims WHERE id = ?;", (claim_id,)).fetchone()
    return dict(row) if row else None


def _check_not_self_claim(claim: dict, actor_user_id: Optional[int]) -> Optional[str]:
    """Ensure users cannot approve or review their own submitted claim."""
    if actor_user_id is not None and int(claim["farmer_id"]) == int(actor_user_id):
        return "Users cannot review, verify, or approve their own submitted claims."
    return None


def get_distinct_villages() -> list[str]:
    """Return sorted distinct village names present in claims."""
    with get_connection() as conn:
        rows = conn.execute("SELECT DISTINCT village FROM claims ORDER BY village ASC;").fetchall()
    return [row["village"] for row in rows if row["village"]]


def get_pending_threshold_hours() -> float:
    """Read configurable pending alert threshold hours from system_config."""
    raw = get_config_value("pending_alert_hours", "48")
    try:
        return max(1.0, float(raw))
    except ValueError:
        return 48.0


def compute_hours_in_stage(claim: dict) -> float:
    """Compute elapsed hours since the current review stage started."""
    stage_ts = claim.get("current_stage_started_at") or claim.get("updated_at") or claim.get("created_at")
    dt = parse_utc(stage_ts)
    if dt is None:
        return 0.0
    elapsed = (datetime.now(timezone.utc) - dt).total_seconds() / 3600.0
    return round(max(0.0, elapsed), 1)


def is_claim_pending_overdue(claim: dict, threshold_hours: Optional[float] = None) -> bool:
    """Return True if an active non-terminal claim has stayed in the same stage past threshold."""
    if claim.get("status") in TERMINAL_STATUSES:
        return False
    limit = threshold_hours if threshold_hours is not None else get_pending_threshold_hours()
    return compute_hours_in_stage(claim) >= limit


def get_pending_claims_over_threshold(threshold_hours: Optional[float] = None) -> list[dict]:
    """Return active claims whose current review stage exceeds the configurable pending limit."""
    limit = threshold_hours if threshold_hours is not None else get_pending_threshold_hours()
    claims = get_officer_claims()
    overdue: list[dict] = []
    for c in claims:
        if is_claim_pending_overdue(c, threshold_hours=limit):
            c["hours_in_stage"] = compute_hours_in_stage(c)
            overdue.append(c)
    return overdue


def get_officer_claims(
    village_filter: str = "All",
    status_filter: str = "All",
    trust_filter: str = "All",
) -> list[dict]:
    """Fetch claims sorted duplicates-first, then lowest Evidence Confidence Score."""
    query = """
        SELECT c.*, u.name AS farmer_name, u.phone AS farmer_phone
        FROM claims c
        JOIN users u ON u.id = c.farmer_id
        WHERE 1 = 1
    """
    params: list = []

    if village_filter and village_filter != "All":
        query += " AND LOWER(TRIM(c.village)) = LOWER(TRIM(?))"
        params.append(village_filter)

    if status_filter and status_filter != "All":
        query += " AND c.status = ?"
        params.append(status_filter)

    query += """
        ORDER BY
            CASE WHEN COALESCE(c.duplicate_count, 0) > 0 THEN 0 ELSE 1 END ASC,
            COALESCE(c.duplicate_count, 0) DESC,
            COALESCE(c.evidence_score, 0) ASC,
            c.id DESC;
    """

    with get_connection() as conn:
        rows = conn.execute(query, tuple(params)).fetchall()

    threshold = get_pending_threshold_hours()
    results: list[dict] = []
    for row in rows:
        item = dict(row)
        score = int(item.get("evidence_score") or 0)
        band = classify_trust_band(score, item.get("weather_status"))
        item["trust_band"] = band
        item["trust_band_capped"] = (score >= 75 and item.get("weather_status") == "Contradicted")
        item["hours_in_stage"] = compute_hours_in_stage(item)
        item["is_pending_overdue"] = is_claim_pending_overdue(item, threshold)
        if trust_filter != "All" and band != trust_filter:
            continue
        results.append(item)
    return results


def get_insurer_claims(status_filter: str = "All") -> list[dict]:
    """Return ONLY Officer-Verified/forwarded and downstream claims for the Insurer desk."""
    placeholders = ", ".join("?" for _ in INSURER_VISIBLE_STATUSES)
    query = f"""
        SELECT c.*, u.name AS farmer_name, u.phone AS farmer_phone
        FROM claims c
        JOIN users u ON u.id = c.farmer_id
        WHERE c.status IN ({placeholders})
    """
    params: list = list(INSURER_VISIBLE_STATUSES)

    if status_filter and status_filter != "All":
        query += " AND c.status = ?"
        params.append(status_filter)

    query += " ORDER BY COALESCE(c.final_decision_locked, 0) ASC, c.id DESC;"

    with get_connection() as conn:
        rows = conn.execute(query, tuple(params)).fetchall()

    threshold = get_pending_threshold_hours()
    results: list[dict] = []
    for row in rows:
        item = dict(row)
        score = int(item.get("evidence_score") or 0)
        item["trust_band"] = classify_trust_band(score, item.get("weather_status"))
        item["trust_band_capped"] = (score >= 75 and item.get("weather_status") == "Contradicted")
        item["hours_in_stage"] = compute_hours_in_stage(item)
        item["is_pending_overdue"] = is_claim_pending_overdue(item, threshold)
        results.append(item)
    return results


def get_senior_approver_claims(status_filter: str = "All") -> list[dict]:
    """Return escalated, high-value, disputed, or senior-reviewed claims."""
    target_statuses = (
        "ESCALATED TO SENIOR",
        "RETURNED FOR REVIEW",
        "APPEAL REQUESTED",
        "APPEAL REVIEW",
        "APPEAL UPHELD",
        "APPEAL RECONSIDERED",
    )
    placeholders = ", ".join("?" for _ in target_statuses)
    query = f"""
        SELECT c.*, u.name AS farmer_name, u.phone AS farmer_phone
        FROM claims c
        JOIN users u ON u.id = c.farmer_id
        WHERE (c.status IN ({placeholders}) OR COALESCE(c.senior_decision, '') != '')
    """
    params: list = list(target_statuses)
    if status_filter and status_filter != "All":
        query += " AND c.status = ?"
        params.append(status_filter)
    query += " ORDER BY c.id DESC;"

    with get_connection() as conn:
        rows = conn.execute(query, tuple(params)).fetchall()

    results: list[dict] = []
    for row in rows:
        item = dict(row)
        score = int(item.get("evidence_score") or 0)
        item["trust_band"] = classify_trust_band(score, item.get("weather_status"))
        item["trust_band_capped"] = (score >= 75 and item.get("weather_status") == "Contradicted")
        item["hours_in_stage"] = compute_hours_in_stage(item)
        results.append(item)
    return results


def start_officer_review(
    claim_id: int,
    officer_name: str,
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Mark a submitted or re-uploaded claim as actively under OFFICER REVIEW."""
    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard

    prev_status = claim["status"]
    now_utc = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE claims
            SET status = 'OFFICER REVIEW',
                assigned_officer = ?,
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (officer_name, now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, prev_status, "OFFICER REVIEW", f"Officer: {officer_name}", "Review started", now_utc)
    add_audit_log(officer_name, "officer", "OFFICER_REVIEW_STARTED", "claims", claim_id, f"{prev_status} -> OFFICER REVIEW")
    log_and_seal_event(claim_id, f"Officer: {officer_name}", "OFFICER REVIEW", "Officer review started.")
    add_notification(
        int(claim["farmer_id"]),
        f"Claim #{claim_id}: Officer Review Started",
        f"Officer {officer_name} has started reviewing your claim.",
        claim_id=claim_id,
    )
    return True, f"Claim #{claim_id} marked as OFFICER REVIEW."


def record_officer_decision(
    claim_id: int,
    officer_name: str,
    new_status: str,
    note: str = "",
    observations: str = "",
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Apply an Officer verification decision, log lifecycle history, notify, and seal hash."""
    allowed = tuple(OFFICER_ACTIONS.values()) + ("OFFICER REVIEW", "NEEDS MORE EVIDENCE", "FORWARDED TO INSURER")
    if new_status not in allowed:
        return False, f"Invalid officer status '{new_status}'."

    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard
    if int(claim.get("final_decision_locked") or 0) == 1:
        return False, "Cannot modify claim after final Insurer decision is locked."

    clean_note = note.strip()
    clean_obs = observations.strip() or clean_note
    if new_status in NEEDS_EVIDENCE_STATUSES and not clean_note:
        return False, "A clear reason is required when requesting additional photographs."

    prev_status = claim["status"]
    now_utc = utc_now_iso()
    req_reason = clean_note if new_status in NEEDS_EVIDENCE_STATUSES else (claim.get("request_reason") or "")
    rej_reason = clean_note if new_status == "Officer Rejected" else (claim.get("rejection_reason") or "")

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE claims
            SET status = ?,
                assigned_officer = ?,
                officer_observations = ?,
                request_reason = ?,
                rejection_reason = ?,
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (new_status, officer_name, clean_obs, req_reason, rej_reason, now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, prev_status, new_status, f"Officer: {officer_name}", clean_note or clean_obs, now_utc)
    add_audit_log(
        officer_name,
        "officer",
        f"OFFICER_{new_status.upper().replace(' ', '_')}",
        "claims",
        claim_id,
        f"{prev_status} -> {new_status}: {clean_note or clean_obs}",
    )
    report_hash = log_and_seal_event(
        claim_id=claim_id,
        actor=f"Officer: {officer_name}",
        action=new_status,
        note=clean_note or clean_obs,
    )

    if new_status in NEEDS_EVIDENCE_STATUSES:
        add_notification(
            int(claim["farmer_id"]),
            f"Claim #{claim_id}: Additional Evidence Requested",
            f"Officer {officer_name} requested more evidence: {clean_note}",
            claim_id=claim_id,
        )
    elif new_status in ("Officer Verified", "FORWARDED TO INSURER"):
        add_notification(
            int(claim["farmer_id"]),
            f"Claim #{claim_id}: Forwarded to Insurer",
            f"Officer {officer_name} verified your field evidence and forwarded the claim to the insurer.",
            claim_id=claim_id,
        )
        _notify_role(
            "insurer",
            f"Claim #{claim_id} Ready for Insurer Review",
            f"Officer {officer_name} verified and forwarded claim #{claim_id} ({claim['village']}).",
            claim_id=claim_id,
        )
    elif new_status == "Officer Rejected":
        add_notification(
            int(claim["farmer_id"]),
            f"Claim #{claim_id}: Rejected by Officer",
            f"Reason: {clean_note or 'No reason specified.'}",
            claim_id=claim_id,
        )

    return True, f"Updated claim #{claim_id} to '{new_status}'. Report hash: {report_hash[:12]}..."


def get_next_round_number(claim_id: int) -> int:
    """Return the next photo submission round_number for a claim."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(round_number), 1) AS max_round FROM photos WHERE claim_id = ?;",
            (claim_id,),
        ).fetchone()
    return int(row["max_round"]) + 1 if row else 2


def record_farmer_reevidence(
    claim_id: int,
    farmer_id: int,
    farmer_name: str,
    note: str = "",
) -> tuple[bool, str]:
    """Return a NEEDS MORE EVIDENCE claim back into OFFICER REVIEW after farmer re-upload."""
    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    if int(claim["farmer_id"]) != int(farmer_id):
        return False, "You can only update your own claims."
    if claim["status"] not in NEEDS_EVIDENCE_STATUSES:
        return False, f"Claim #{claim_id} is not awaiting additional evidence."

    now_utc = utc_now_iso()
    prev_status = claim["status"]
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE claims
            SET status = 'OFFICER REVIEW',
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (now_utc, now_utc, claim_id),
        )
        conn.commit()

    clean_note = note.strip() or "Additional evidence uploaded."
    add_stage_history(claim_id, prev_status, "FARMER RE-UPLOADS EVIDENCE", f"Farmer: {farmer_name}", clean_note, now_utc)
    add_stage_history(claim_id, "FARMER RE-UPLOADS EVIDENCE", "OFFICER REVIEW", "HarvestProof System", "Returned for officer re-review", now_utc)
    add_audit_log(farmer_name, "farmer", "REEVIDENCE_UPLOADED", "claims", claim_id, clean_note)
    report_hash = log_and_seal_event(
        claim_id=claim_id,
        actor=f"Farmer: {farmer_name}",
        action="Additional Evidence Submitted -> OFFICER REVIEW",
        note=clean_note,
    )
    _notify_role(
        "officer",
        f"Claim #{claim_id}: Additional Evidence Uploaded",
        f"Farmer {farmer_name} re-uploaded evidence for claim #{claim_id}. Claim returned to Officer Review.",
        claim_id=claim_id,
    )
    return True, f"Additional evidence submitted for claim #{claim_id} and returned to Officer Review. Hash: {report_hash[:12]}..."


def should_escalate_claim(
    claim: dict,
    approved_amount: Optional[float] = None,
    is_disputed: bool = False,
) -> tuple[bool, str]:
    """Evaluate configurable escalation rules for Senior Insurance Approver review."""
    try:
        threshold = float(get_config_value("escalation_amount_threshold", "50000"))
    except ValueError:
        threshold = 50000.0
    escalate_disputed = get_config_value("escalate_disputed_claims", "true").strip().lower() == "true"

    reasons: list[str] = []
    if approved_amount is not None and approved_amount >= threshold:
        reasons.append(f"High-value claim (INR {approved_amount:,.2f} >= threshold INR {threshold:,.2f})")
    if is_disputed and escalate_disputed:
        reasons.append("Disputed or appealed claim flagged by escalation rule")
    if reasons:
        return True, "; ".join(reasons)
    return False, ""


def record_insurer_decision(
    claim_id: int,
    insurer_name: str,
    new_status: str,
    note: str = "",
    approved_amount: Optional[float] = None,
    escalate: bool = False,
    escalation_reason: str = "",
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Record an Insurer decision, enforce rejection reasons, lock or escalate per rules."""
    allowed = tuple(INSURER_ACTIONS.values()) + ("APPROVED", "REJECTED", "ESCALATED TO SENIOR")
    if new_status not in allowed:
        return False, f"Invalid insurer decision '{new_status}'."

    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard
    if int(claim.get("final_decision_locked") or 0) == 1:
        return False, "Final decision is already locked and cannot be repeated."
    if claim["status"] not in FORWARDED_READY_STATUSES:
        return False, f"Insurer can decide only on forwarded/verified claims (current: {claim['status']})."

    clean_note = note.strip()
    if new_status in ("Insurer Rejected", "REJECTED") and not clean_note:
        return False, "A rejection reason is mandatory when rejecting a claim."

    prev_status = claim["status"]
    now_utc = utc_now_iso()

    # Check configurable escalation rules for approved or manually escalated claims.
    should_esc, rule_reason = should_escalate_claim(
        claim,
        approved_amount=approved_amount,
        is_disputed=escalate or (prev_status == "APPEAL RECONSIDERED"),
    )
    if escalate or new_status == "ESCALATED TO SENIOR" or (new_status in ("Insurer Accepted", "APPROVED") and should_esc):
        esc_note = escalation_reason.strip() or rule_reason or clean_note or "Escalated for Senior Approver review."
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE claims
                SET status = 'ESCALATED TO SENIOR',
                    insurer_decision = ?,
                    approved_amount = COALESCE(?, approved_amount),
                    escalation_reason = ?,
                    escalated_by = ?,
                    updated_at = ?,
                    current_stage_started_at = ?
                WHERE id = ?;
                """,
                (new_status, approved_amount, esc_note, insurer_name, now_utc, now_utc, claim_id),
            )
            conn.commit()

        add_stage_history(claim_id, prev_status, "ESCALATED TO SENIOR", f"Insurer: {insurer_name}", esc_note, now_utc)
        add_audit_log(insurer_name, "insurer", "CLAIM_ESCALATED", "claims", claim_id, esc_note)
        report_hash = log_and_seal_event(claim_id, f"Insurer: {insurer_name}", "ESCALATED TO SENIOR", esc_note)
        _notify_role(
            "senior_approver",
            f"Claim #{claim_id} Escalated for Senior Review",
            f"Insurer {insurer_name} escalated claim #{claim_id}: {esc_note}",
            claim_id=claim_id,
        )
        add_notification(
            int(claim["farmer_id"]),
            f"Claim #{claim_id}: Escalated to Senior Approver",
            f"Your claim was escalated for senior review ({esc_note}).",
            claim_id=claim_id,
        )
        return True, f"Claim #{claim_id} escalated to Senior Insurance Approver. Hash: {report_hash[:12]}..."

    lock_flag = 1 if new_status in ("Insurer Accepted", "APPROVED", "Insurer Rejected", "REJECTED") else 0
    rej_reason = clean_note if new_status in ("Insurer Rejected", "REJECTED") else (claim.get("rejection_reason") or "")

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE claims
            SET status = ?,
                insurer_decision = ?,
                rejection_reason = ?,
                approved_amount = COALESCE(?, approved_amount),
                final_decision_locked = ?,
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (new_status, new_status, rej_reason, approved_amount, lock_flag, now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, prev_status, new_status, f"Insurer: {insurer_name}", clean_note, now_utc)
    add_audit_log(
        insurer_name,
        "insurer",
        f"INSURER_{new_status.upper().replace(' ', '_')}",
        "claims",
        claim_id,
        f"{prev_status} -> {new_status} (locked={lock_flag}): {clean_note}",
    )
    report_hash = log_and_seal_event(
        claim_id=claim_id,
        actor=f"Insurer: {insurer_name}",
        action=new_status,
        note=clean_note,
    )
    add_notification(
        int(claim["farmer_id"]),
        f"Claim #{claim_id}: Insurer Decision ({new_status})",
        clean_note or f"Insurer {insurer_name} recorded decision: {new_status}.",
        claim_id=claim_id,
    )
    return True, f"Decision '{new_status}' recorded for claim #{claim_id}. Hash: {report_hash[:12]}..."


def record_senior_decision(
    claim_id: int,
    senior_name: str,
    decision: str,
    reason: str,
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Allow Senior Insurance Approver to approve, return for review, or reject escalated claims."""
    if decision not in SENIOR_ACTIONS.values():
        return False, f"Invalid senior decision '{decision}'."
    clean_reason = reason.strip()
    if not clean_reason:
        return False, "A decision reason is required."

    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard

    prev_status = claim["status"]
    now_utc = utc_now_iso()

    if decision == "APPROVE":
        target_status = "Insurer Accepted"
        lock_flag = 1
        rej_reason = claim.get("rejection_reason") or ""
    elif decision == "RETURN_FOR_REVIEW":
        target_status = "RETURNED FOR REVIEW"
        lock_flag = 0
        rej_reason = claim.get("rejection_reason") or ""
    else:
        target_status = "Insurer Rejected"
        lock_flag = 1
        rej_reason = clean_reason

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE claims
            SET status = ?,
                senior_decision = ?,
                senior_reason = ?,
                rejection_reason = ?,
                final_decision_locked = ?,
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (target_status, decision, clean_reason, rej_reason, lock_flag, now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, prev_status, target_status, f"Senior Approver: {senior_name}", clean_reason, now_utc)
    add_audit_log(senior_name, "senior_approver", f"SENIOR_{decision}", "claims", claim_id, clean_reason)
    report_hash = log_and_seal_event(
        claim_id=claim_id,
        actor=f"Senior Approver: {senior_name}",
        action=f"{decision} -> {target_status}",
        note=clean_reason,
    )

    add_notification(
        int(claim["farmer_id"]),
        f"Claim #{claim_id}: Senior Approver Decision ({target_status})",
        clean_reason,
        claim_id=claim_id,
    )
    _notify_role(
        "insurer",
        f"Claim #{claim_id}: Senior Review Complete ({target_status})",
        f"Senior Approver {senior_name}: {clean_reason}",
        claim_id=claim_id,
    )
    return True, f"Senior decision '{target_status}' recorded for claim #{claim_id}. Hash: {report_hash[:12]}..."


def add_pending_followup_note(claim_id: int, actor_name: str, actor_role: str, note: str) -> tuple[bool, str]:
    """Attach an authorized follow-up note to an overdue/pending claim without altering approval."""
    clean_note = note.strip()
    if not clean_note:
        return False, "Follow-up note cannot be empty."
    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."

    report_hash = log_and_seal_event(
        claim_id=claim_id,
        actor=f"{actor_role.capitalize()}: {actor_name}",
        action="Pending Follow-up Note",
        note=clean_note,
    )
    add_audit_log(actor_name, actor_role, "PENDING_FOLLOWUP", "claims", claim_id, clean_note)
    return True, f"Follow-up note recorded on claim #{claim_id}. Hash: {report_hash[:12]}..."


def record_ai_override(
    claim_id: int,
    reviewer_name: str,
    reviewer_role: str,
    new_label: str,
    reason: str,
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Allow human reviewers to override CLIP AI output while preserving original prediction."""
    clean_reason = reason.strip()
    if not clean_reason:
        return False, "An override reason is required."
    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard

    now_utc = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE claims
            SET ai_override_label = ?,
                ai_override_reason = ?,
                ai_overridden_by = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (new_label.strip(), clean_reason, f"{reviewer_role}: {reviewer_name}", now_utc, claim_id),
        )
        conn.commit()

    add_audit_log(
        reviewer_name,
        reviewer_role,
        "AI_OVERRIDE",
        "claims",
        claim_id,
        f"AI={claim.get('ai_damage')} -> Override={new_label}: {clean_reason}",
    )
    report_hash = log_and_seal_event(
        claim_id=claim_id,
        actor=f"{reviewer_role.capitalize()}: {reviewer_name}",
        action=f"AI Override ({new_label})",
        note=clean_reason,
    )
    return True, f"AI override to '{new_label}' recorded. Hash: {report_hash[:12]}..."


def save_farmer_bank_profile_from_account(
    farmer_id: int,
    farmer_name: str,
    account_holder: str,
    bank_name: str,
    ifsc: str,
    account_number: str,
) -> tuple[bool, str]:
    """Accept full account number once, discard it immediately, and persist ONLY last 4 digits."""
    digits_only = re.sub(r"\D", "", account_number or "")
    if len(digits_only) < 4:
        return False, "Please enter a valid account number (at least 4 digits)."
    last_four = digits_only[-4:]
    ok, msg = save_farmer_bank_profile(
        farmer_id=farmer_id,
        account_holder=account_holder,
        bank_name=bank_name,
        ifsc=ifsc,
        last_four_digits=last_four,
    )
    if ok:
        add_audit_log(
            farmer_name,
            "farmer",
            "BANK_PROFILE_SAVED",
            "farmer_bank_profiles",
            farmer_id,
            f"Saved masked bank XXXXXX{last_four} ({ifsc.strip().upper()}, {bank_name.strip()})",
        )
        # If any payout for this farmer is in PAYMENT FAILED, move claim back to PAYMENT INITIATED.
        now_utc = utc_now_iso()
        with get_connection() as conn:
            failed_rows = conn.execute(
                "SELECT id, claim_id FROM payouts WHERE farmer_id = ? AND status = 'PAYMENT FAILED';",
                (farmer_id,),
            ).fetchall()
            for row in failed_rows:
                p_id = int(row["id"])
                c_id = int(row["claim_id"])
                conn.execute(
                    """
                    UPDATE payouts
                    SET status = 'PAYMENT INITIATED',
                        account_holder = ?,
                        bank_name = ?,
                        ifsc = ?,
                        last_four_digits = ?,
                        failure_reason = '',
                        updated_at = ?
                    WHERE id = ?;
                    """,
                    (account_holder.strip(), bank_name.strip(), ifsc.strip().upper(), last_four, now_utc, p_id),
                )
                conn.execute(
                    "UPDATE claims SET status = 'PAYMENT INITIATED', updated_at = ?, current_stage_started_at = ? WHERE id = ?;",
                    (now_utc, now_utc, c_id),
                )
            conn.commit()
        for row in failed_rows:
            c_id = int(row["claim_id"])
            add_stage_history(
                c_id,
                "PAYMENT FAILED",
                "PAYMENT INITIATED",
                f"Farmer: {farmer_name}",
                f"Updated masked bank details to XXXXXX{last_four}",
                now_utc,
            )
            add_audit_log(farmer_name, "farmer", "PAYOUT_RETRY_REQUESTED", "claims", c_id, f"Masked XXXXXX{last_four}")
            log_and_seal_event(
                c_id,
                f"Farmer: {farmer_name}",
                "PAYMENT INITIATED",
                f"Updated masked bank details to XXXXXX{last_four} (simulated retry)",
            )
            _notify_role(
                "insurer",
                f"Claim #{c_id}: Bank Details Updated",
                f"Farmer {farmer_name} corrected masked bank details (XXXXXX{last_four}). Simulated payment re-queued.",
                claim_id=c_id,
            )
    return ok, msg


def mask_account_last4(last_four: str) -> str:
    """Format stored last 4 digits as XXXXXX1234."""
    clean = (last_four or "").strip()
    return f"XXXXXX{clean}" if clean else "Not saved"


def save_farmer_bank_profile(
    farmer_id: int,
    account_holder: str,
    bank_name: str,
    ifsc: str,
    last_four_digits: str,
) -> tuple[bool, str]:
    """Store ONLY masked bank payout fields (never full account numbers, CVV, PIN, or OTP)."""
    holder = account_holder.strip()
    bank = bank_name.strip()
    clean_ifsc = ifsc.strip().upper()
    last4 = last_four_digits.strip()

    if not holder or not bank or not clean_ifsc or not last4:
        return False, "All masked bank profile fields are required."
    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", clean_ifsc):
        return False, "IFSC must be 11 characters (e.g., SBIN0001234)."
    if not re.fullmatch(r"\d{4}", last4):
        return False, "Store ONLY the last 4 digits of the account number (exact 4 digits)."

    now_utc = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO farmer_bank_profiles (farmer_id, account_holder, bank_name, ifsc, last_four_digits, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(farmer_id) DO UPDATE SET
                account_holder = excluded.account_holder,
                bank_name = excluded.bank_name,
                ifsc = excluded.ifsc,
                last_four_digits = excluded.last_four_digits,
                updated_at = excluded.updated_at;
            """,
            (farmer_id, holder, bank, clean_ifsc, last4, now_utc),
        )
        conn.commit()
    return True, f"Masked bank profile saved (****{last4}, {clean_ifsc})."


def get_farmer_bank_profile(farmer_id: int) -> Optional[dict]:
    """Return masked bank profile for a farmer if saved."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM farmer_bank_profiles WHERE farmer_id = ?;",
            (farmer_id,),
        ).fetchone()
    return dict(row) if row else None


def get_claim_payout(claim_id: int) -> Optional[dict]:
    """Return the simulated payout record for a claim if present."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM payouts WHERE claim_id = ? ORDER BY id DESC LIMIT 1;",
            (claim_id,),
        ).fetchone()
    return dict(row) if row else None


def get_all_payouts() -> list[dict]:
    """Return all simulated payout records joined with claim and farmer info."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT p.*, c.crop, c.claimed_damage, c.village, u.name AS farmer_name
            FROM payouts p
            JOIN claims c ON c.id = p.claim_id
            JOIN users u ON u.id = p.farmer_id
            ORDER BY p.id DESC;
            """
        ).fetchall()
    return [dict(r) for r in rows]


def set_approved_payout_amount(
    claim_id: int,
    insurer_name: str,
    approved_amount: float,
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Enter approved compensation amount for an approved claim (Module C)."""
    if approved_amount <= 0:
        return False, "Approved compensation amount must be greater than zero."
    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard
    if claim["status"] not in APPROVED_STATUSES:
        return False, f"Claim must be approved before entering payout amount (current: {claim['status']})."

    now_utc = utc_now_iso()
    prev_status = claim["status"]
    bank = get_farmer_bank_profile(int(claim["farmer_id"])) or {}

    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM payouts WHERE claim_id = ?;", (claim_id,)).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE payouts
                SET approved_amount = ?,
                    status = 'AMOUNT ENTERED',
                    account_holder = ?,
                    bank_name = ?,
                    ifsc = ?,
                    last_four_digits = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    approved_amount,
                    bank.get("account_holder", ""),
                    bank.get("bank_name", ""),
                    bank.get("ifsc", ""),
                    bank.get("last_four_digits", ""),
                    now_utc,
                    existing["id"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO payouts (
                    claim_id, farmer_id, approved_amount, status,
                    account_holder, bank_name, ifsc, last_four_digits, updated_at
                )
                VALUES (?, ?, ?, 'AMOUNT ENTERED', ?, ?, ?, ?, ?);
                """,
                (
                    claim_id,
                    claim["farmer_id"],
                    approved_amount,
                    bank.get("account_holder", ""),
                    bank.get("bank_name", ""),
                    bank.get("ifsc", ""),
                    bank.get("last_four_digits", ""),
                    now_utc,
                ),
            )

        conn.execute(
            """
            UPDATE claims
            SET approved_amount = ?,
                status = 'AMOUNT ENTERED',
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (approved_amount, now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, prev_status, "AMOUNT ENTERED", f"Insurer: {insurer_name}", f"INR {approved_amount:,.2f}", now_utc)
    add_audit_log(insurer_name, "insurer", "PAYOUT_AMOUNT_ENTERED", "payouts", claim_id, f"INR {approved_amount:,.2f}")
    log_and_seal_event(claim_id, f"Insurer: {insurer_name}", "AMOUNT ENTERED", f"Approved amount INR {approved_amount:,.2f}")
    add_notification(
        int(claim["farmer_id"]),
        f"Claim #{claim_id}: Compensation Amount Entered",
        f"Approved simulated amount: INR {approved_amount:,.2f}. Ensure masked bank details are updated.",
        claim_id=claim_id,
    )
    return True, f"Compensation amount INR {approved_amount:,.2f} recorded for claim #{claim_id}."


def initiate_simulated_payment(
    claim_id: int,
    insurer_name: str,
    simulate_failure: bool = False,
    failure_reason: str = "",
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Simulate payout execution (PAID or PAYMENT FAILED) without real banking transfers."""
    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard

    payout = get_claim_payout(claim_id)
    if payout is None:
        return False, "Enter approved compensation amount before initiating simulated payment."

    bank = get_farmer_bank_profile(int(claim["farmer_id"]))
    if bank is None:
        return False, "Farmer must save masked bank details (holder, bank, IFSC, last 4 digits) first."

    now_utc = utc_now_iso()
    tx_ref = f"SIM-TXN-{claim_id}-{uuid.uuid4().hex[:8].upper()}"
    add_stage_history(claim_id, claim["status"], "PAYMENT INITIATED", f"Insurer: {insurer_name}", tx_ref, now_utc)

    if simulate_failure:
        reason = failure_reason.strip() or "Simulated bank detail mismatch (prototype failure)."
        final_payout_status = "PAYMENT FAILED"
        with get_connection() as conn:
            conn.execute(
                """
                UPDATE payouts
                SET status = 'PAYMENT FAILED',
                    account_holder = ?,
                    bank_name = ?,
                    ifsc = ?,
                    last_four_digits = ?,
                    transaction_ref = ?,
                    failure_reason = ?,
                    initiated_by = ?,
                    updated_at = ?
                WHERE id = ?;
                """,
                (
                    bank["account_holder"],
                    bank["bank_name"],
                    bank["ifsc"],
                    bank["last_four_digits"],
                    tx_ref,
                    reason,
                    insurer_name,
                    now_utc,
                    payout["id"],
                ),
            )
            conn.execute(
                "UPDATE claims SET status = 'PAYMENT FAILED', updated_at = ?, current_stage_started_at = ? WHERE id = ?;",
                (now_utc, now_utc, claim_id),
            )
            conn.commit()
        add_stage_history(claim_id, "PAYMENT INITIATED", "PAYMENT FAILED", f"Insurer: {insurer_name}", reason, now_utc)
        add_audit_log(insurer_name, "insurer", "PAYOUT_FAILED", "payouts", claim_id, f"{tx_ref}: {reason}")
        log_and_seal_event(claim_id, f"Insurer: {insurer_name}", "PAYMENT FAILED", f"{tx_ref}: {reason}")
        add_notification(
            int(claim["farmer_id"]),
            f"Claim #{claim_id}: Simulated Payment Failed",
            f"Reason: {reason}. Please update your masked bank details so payment can be re-initiated.",
            claim_id=claim_id,
        )
        return True, f"Simulated payment marked FAILED ({tx_ref}). Farmer notified to correct bank details."

    final_payout_status = "PAID"
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE payouts
            SET status = ?,
                account_holder = ?,
                bank_name = ?,
                ifsc = ?,
                last_four_digits = ?,
                transaction_ref = ?,
                simulated_paid_at = ?,
                failure_reason = '',
                initiated_by = ?,
                updated_at = ?
            WHERE id = ?;
            """,
            (
                final_payout_status,
                bank["account_holder"],
                bank["bank_name"],
                bank["ifsc"],
                bank["last_four_digits"],
                tx_ref,
                now_utc,
                insurer_name,
                now_utc,
                payout["id"],
            ),
        )
        conn.execute(
            "UPDATE claims SET status = 'PAID', updated_at = ?, current_stage_started_at = ? WHERE id = ?;",
            (now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, "PAYMENT INITIATED", "PAID", f"Insurer: {insurer_name}", tx_ref, now_utc)
    add_audit_log(insurer_name, "insurer", "PAYOUT_SIMULATED_PAID", "payouts", claim_id, f"{tx_ref} to XXXXXX{bank['last_four_digits']}")
    log_and_seal_event(
        claim_id,
        f"Insurer: {insurer_name}",
        "SIMULATED PAYMENT PAID",
        f"Ref {tx_ref} to ****{bank['last_four_digits']} ({bank['ifsc']})",
    )
    add_notification(
        int(claim["farmer_id"]),
        f"Claim #{claim_id}: Simulated Payout Marked Paid",
        f"Reference {tx_ref} (INR {payout['approved_amount']:,.2f}). Please confirm receipt to close the claim.",
        claim_id=claim_id,
    )
    return True, f"Simulated payment PAID ({tx_ref})."


def confirm_farmer_payment_receipt(claim_id: int, farmer_id: int, farmer_name: str) -> tuple[bool, str]:
    """Allow farmer to confirm simulated payout receipt and transition claim to CLOSED."""
    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    if int(claim["farmer_id"]) != int(farmer_id):
        return False, "You can only confirm payouts for your own claims."
    payout = get_claim_payout(claim_id)
    if payout is None or payout["status"] != "PAID":
        return False, "Payout can be confirmed only after simulated payment is marked PAID."

    now_utc = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            "UPDATE payouts SET status = 'FARMER CONFIRMS RECEIPT', farmer_confirmed_at = ?, updated_at = ? WHERE id = ?;",
            (now_utc, now_utc, payout["id"]),
        )
        conn.execute(
            "UPDATE claims SET status = 'CLOSED', updated_at = ?, current_stage_started_at = ? WHERE id = ?;",
            (now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, "PAID", "FARMER CONFIRMS RECEIPT", f"Farmer: {farmer_name}", payout["transaction_ref"], now_utc)
    add_stage_history(claim_id, "FARMER CONFIRMS RECEIPT", "CLOSED", "HarvestProof System", "Receipt confirmed", now_utc)
    add_audit_log(farmer_name, "farmer", "PAYOUT_RECEIPT_CONFIRMED", "payouts", claim_id, f"Confirmed {payout['transaction_ref']} -> CLOSED")
    report_hash = log_and_seal_event(
        claim_id,
        f"Farmer: {farmer_name}",
        "FARMER CONFIRMS RECEIPT -> CLOSED",
        f"Confirmed simulated ref {payout['transaction_ref']}",
    )
    _notify_role(
        "insurer",
        f"Claim #{claim_id}: Closed After Farmer Receipt Confirmation",
        f"Farmer {farmer_name} confirmed simulated payout {payout['transaction_ref']}.",
        claim_id=claim_id,
    )
    return True, f"Receipt confirmed and Claim #{claim_id} CLOSED. Hash: {report_hash[:12]}..."


def submit_claim_appeal(
    claim_id: int,
    farmer_id: int,
    farmer_name: str,
    appeal_reason: str,
    evidence_paths: Optional[list[str]] = None,
) -> tuple[bool, str]:
    """Allow a farmer to appeal a rejected claim while preserving the original rejection."""
    clean_reason = appeal_reason.strip()
    if not clean_reason:
        return False, "An appeal reason is required."

    claim = _fetch_claim_core(claim_id)
    if claim is None:
        return False, "Claim not found."
    if int(claim["farmer_id"]) != int(farmer_id):
        return False, "You can only appeal your own rejected claims."
    if claim["status"] not in REJECTED_STATUSES:
        return False, f"Only rejected claims can be appealed (current: {claim['status']})."

    # Allow each claim to be appealed once only.
    with get_connection() as conn:
        existing_appeal = conn.execute(
            "SELECT id FROM appeals WHERE claim_id = ? LIMIT 1;",
            (claim_id,),
        ).fetchone()
    if existing_appeal is not None:
        return False, f"Claim #{claim_id} has already been appealed once."

    now_utc = utc_now_iso()
    prev_status = claim["status"]
    orig_reason = claim.get("rejection_reason") or ""
    paths_json = json.dumps(evidence_paths or [])
    escalate_disputed = get_config_value("escalate_disputed_claims", "true").strip().lower() == "true"
    esc_reason = "Disputed/appealed claim routed to Senior Approver per system_config" if escalate_disputed else ""

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO appeals (
                claim_id, farmer_id, original_decision, original_rejection_reason,
                appeal_reason, evidence_paths, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'APPEAL REQUESTED', ?);
            """,
            (claim_id, farmer_id, prev_status, orig_reason, clean_reason, paths_json, now_utc),
        )
        conn.execute(
            """
            UPDATE claims
            SET status = 'APPEAL REQUESTED',
                escalation_reason = CASE WHEN ? != '' THEN ? ELSE escalation_reason END,
                final_decision_locked = 0,
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (esc_reason, esc_reason, now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(claim_id, prev_status, "APPEAL REQUESTED", f"Farmer: {farmer_name}", clean_reason, now_utc)
    add_audit_log(farmer_name, "farmer", "APPEAL_SUBMITTED", "claims", claim_id, clean_reason)
    report_hash = log_and_seal_event(claim_id, f"Farmer: {farmer_name}", "APPEAL REQUESTED", clean_reason)
    _notify_role(
        "senior_approver",
        f"Claim #{claim_id}: Appeal Requested",
        f"Farmer {farmer_name} appealed {prev_status}: {clean_reason}",
        claim_id=claim_id,
    )
    _notify_role(
        "insurer",
        f"Claim #{claim_id}: Appeal Requested",
        f"Farmer {farmer_name} appealed {prev_status}: {clean_reason}",
        claim_id=claim_id,
    )
    return True, f"Appeal submitted for claim #{claim_id} (original rejection preserved). Hash: {report_hash[:12]}..."


def get_claim_appeals(claim_id: int) -> list[dict]:
    """Return appeals filed for a specific claim."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM appeals WHERE claim_id = ? ORDER BY id DESC;",
            (claim_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_all_appeals(status_filter: str = "All") -> list[dict]:
    """Return all appeals joined with claim and farmer metadata."""
    query = """
        SELECT a.*, c.crop, c.claimed_damage, c.village, c.assigned_officer,
               u.name AS farmer_name
        FROM appeals a
        JOIN claims c ON c.id = a.claim_id
        JOIN users u ON u.id = a.farmer_id
        WHERE 1 = 1
    """
    params: list = []
    if status_filter != "All":
        query += " AND a.status = ?"
        params.append(status_filter)
    query += " ORDER BY a.id DESC;"
    with get_connection() as conn:
        rows = conn.execute(query, tuple(params)).fetchall()
    return [dict(r) for r in rows]


def review_claim_appeal(
    appeal_id: int,
    reviewer_name: str,
    reviewer_role: str,
    decision: str,
    decision_reason: str,
    actor_user_id: Optional[int] = None,
) -> tuple[bool, str]:
    """Decide an appeal (UPHELD or RECONSIDERED) while preserving original rejection history."""
    if decision not in ("UPHELD", "RECONSIDERED"):
        return False, "Appeal decision must be 'UPHELD' or 'RECONSIDERED'."
    clean_reason = decision_reason.strip()
    if not clean_reason:
        return False, "An appeal decision reason is required."

    with get_connection() as conn:
        appeal_row = conn.execute("SELECT * FROM appeals WHERE id = ?;", (appeal_id,)).fetchone()
    if appeal_row is None:
        return False, "Appeal record not found."
    appeal = dict(appeal_row)
    claim = _fetch_claim_core(int(appeal["claim_id"]))
    if claim is None:
        return False, "Associated claim not found."
    guard = _check_not_self_claim(claim, actor_user_id)
    if guard:
        return False, guard

    now_utc = utc_now_iso()
    claim_id = int(appeal["claim_id"])
    target_claim_status = "APPEAL UPHELD" if decision == "UPHELD" else "APPEAL RECONSIDERED"
    lock_flag = 1 if decision == "UPHELD" else 0

    with get_connection() as conn:
        conn.execute(
            """
            UPDATE appeals
            SET status = ?,
                reviewer = ?,
                decision_reason = ?,
                reviewed_at = ?
            WHERE id = ?;
            """,
            (decision, f"{reviewer_role}: {reviewer_name}", clean_reason, now_utc, appeal_id),
        )
        conn.execute(
            """
            UPDATE claims
            SET status = ?,
                final_decision_locked = ?,
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (target_claim_status, lock_flag, now_utc, now_utc, claim_id),
        )
        conn.commit()

    add_stage_history(
        claim_id,
        claim["status"],
        target_claim_status,
        f"{reviewer_role}: {reviewer_name}",
        clean_reason,
        now_utc,
    )
    add_audit_log(reviewer_name, reviewer_role, f"APPEAL_{decision}", "appeals", appeal_id, clean_reason)
    report_hash = log_and_seal_event(
        claim_id=claim_id,
        actor=f"{reviewer_role.capitalize()}: {reviewer_name}",
        action=f"Appeal {decision}",
        note=clean_reason,
    )
    add_notification(
        int(claim["farmer_id"]),
        f"Claim #{claim_id}: Appeal {decision}",
        f"Reviewer {reviewer_name}: {clean_reason}",
        claim_id=claim_id,
    )
    return True, f"Appeal #{appeal_id} marked {decision}. Claim #{claim_id} is now {target_claim_status}. Hash: {report_hash[:12]}..."
