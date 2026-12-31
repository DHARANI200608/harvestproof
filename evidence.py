"""Tamper-evident SHA-256 evidence snapshot, audit trail hash chain, QR code, and PDF generation.

Integrity design (v2):
- **Evidence Snapshot Hash** (`reports.report_hash`): Covers immutable submission evidence ONLY:
  core claim fields (crop, damage, area, location, description, event_date, created_at, AI outputs,
  affected_percent, weather check, report_status, evidence_score) plus every photo's metadata and
  raw file SHA-256 bytes digest. Mutable workflow fields (such as `claims.status`) and later
  workflow events (officer review, bank update, payout steps, weather-flag review) are NOT inside
  the evidence hash so normal claim progress never triggers a false "Changed" warning.
- **Audit Trail Hash Chain**: Separate SHA-256 chain over chronological `claim_events` rows,
  displayed alongside the evidence hash for full end-to-end accountability.
"""

import hashlib
import io
import json
from pathlib import Path
from typing import Optional

from database import add_claim_event, get_connection, get_stage_history
from deadline import format_ist, utc_now_iso
from scoring import classify_trust_band

HASH_LIMIT_NOTE = (
    "Tamper-evidence limit: the SHA-256 evidence hash detects edits to core claim fields or photo files "
    "without being invalidated by normal workflow events (officer review, bank update, payout). "
    "Someone with full local database access could alter both the records and stored hashes."
)


def compute_bytes_sha256(data: bytes) -> str:
    """Compute SHA-256 hex digest of raw bytes."""
    return hashlib.sha256(data).hexdigest()


def _file_sha256(file_path: str) -> str:
    """Compute SHA-256 hex digest of an image file on disk, or 'MISSING_FILE'."""
    path = Path(file_path)
    if not path.is_file():
        return "MISSING_FILE"
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def backfill_photo_sha256(claim_id: Optional[int] = None) -> int:
    """Populate photos.sha256_hash for rows where it is NULL or empty. Returns updated count."""
    updated = 0
    with get_connection() as conn:
        if claim_id is not None:
            rows = conn.execute(
                "SELECT id, file_path FROM photos WHERE claim_id = ? AND (sha256_hash IS NULL OR sha256_hash = '');",
                (claim_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, file_path FROM photos WHERE sha256_hash IS NULL OR sha256_hash = '';"
            ).fetchall()
        for row in rows:
            digest = _file_sha256(row["file_path"])
            if digest != "MISSING_FILE":
                conn.execute("UPDATE photos SET sha256_hash = ? WHERE id = ?;", (digest, row["id"]))
                updated += 1
        conn.commit()
    return updated


def compute_claim_data_hash(claim_id: int) -> Optional[str]:
    """Compute SHA-256 hash of a claim's immutable core evidence fields."""
    snapshot = build_claim_snapshot(claim_id)
    if snapshot is None:
        return None
    canonical = json.dumps(snapshot["claim"], sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compute_workflow_chain_hash(claim_id: int, max_event_id: Optional[int] = None) -> str:
    """Compute a separate SHA-256 hash chain over chronological claim_events rows."""
    with get_connection() as conn:
        if max_event_id is not None:
            rows = conn.execute(
                """
                SELECT id, actor, action, note, created_at
                FROM claim_events
                WHERE claim_id = ? AND id <= ?
                ORDER BY id ASC;
                """,
                (claim_id, max_event_id),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT id, actor, action, note, created_at
                FROM claim_events
                WHERE claim_id = ?
                ORDER BY id ASC;
                """,
                (claim_id,),
            ).fetchall()

    prev = "0" * 64
    for ev in rows:
        payload = json.dumps(
            {
                "prev": prev,
                "id": ev["id"],
                "actor": ev["actor"],
                "action": ev["action"],
                "note": ev["note"],
                "created_at": ev["created_at"],
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        )
        prev = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return prev


def build_claim_snapshot(claim_id: int, max_event_id: Optional[int] = None) -> Optional[dict]:
    """Build canonical IMMUTABLE EVIDENCE snapshot (core claim fields + photo SHA-256 hashes).

    Note: mutable workflow fields (`status`, payouts, bank updates) and post-submission
    `claim_events` are intentionally excluded here so normal claim progression never causes
    a false "Changed" tamper warning. `max_event_id` is kept only for signature compatibility.
    """
    _ = max_event_id
    with get_connection() as conn:
        claim_row = conn.execute("SELECT * FROM claims WHERE id = ?;", (claim_id,)).fetchone()
        if claim_row is None:
            return None

        photo_rows = conn.execute(
            """
            SELECT id, file_path, label, taken_at, ai_label, ai_confidence, photo_hash, quality_note, photo_role
            FROM photos
            WHERE claim_id = ? AND COALESCE(photo_role, 'damage') IN ('damage', 'baseline')
            ORDER BY id ASC;
            """,
            (claim_id,),
        ).fetchall()

    claim_dict = {
        "id": claim_row["id"],
        "farmer_id": claim_row["farmer_id"],
        "crop": claim_row["crop"],
        "claimed_damage": claim_row["claimed_damage"],
        "area_acres": claim_row["area_acres"],
        "latitude": claim_row["latitude"],
        "longitude": claim_row["longitude"],
        "village": claim_row["village"],
        "description": claim_row["description"],
        "event_date": claim_row["event_date"],
        "created_at": claim_row["created_at"],
        "ai_damage": claim_row["ai_damage"],
        "ai_confidence": claim_row["ai_confidence"],
        "probe_damage": claim_row["probe_damage"],
        "probe_confidence": claim_row["probe_confidence"],
        "affected_percent": claim_row["affected_percent"],
        "weather_status": claim_row["weather_status"],
        "weather_note": claim_row["weather_note"],
        "report_status": claim_row["report_status"],
        "evidence_score": claim_row["evidence_score"],
    }

    photos_list = [
        {
            "id": p["id"],
            "label": p["label"],
            "photo_role": p["photo_role"],
            "taken_at": p["taken_at"],
            "ai_label": p["ai_label"],
            "ai_confidence": p["ai_confidence"],
            "photo_dhash": p["photo_hash"],
            "quality_note": p["quality_note"],
            "file_sha256": _file_sha256(p["file_path"]),
        }
        for p in photo_rows
    ]

    return {
        "schema_version": 2,
        "claim": claim_dict,
        "photos": photos_list,
    }


def compute_snapshot_hash(snapshot: dict) -> str:
    """Serialize snapshot deterministically to JSON and return its SHA-256 hex digest."""
    canonical = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def issue_report_hash(claim_id: int, issued_by: str) -> tuple[bool, str]:
    """Backfill photo SHA-256 hashes, hash the evidence snapshot, and store in reports."""
    now_utc = utc_now_iso()
    backfill_photo_sha256(claim_id)
    snapshot = build_claim_snapshot(claim_id)
    if snapshot is None:
        return False, "Claim not found."

    with get_connection() as conn:
        ev_row = conn.execute(
            "SELECT MAX(id) AS last_id FROM claim_events WHERE claim_id = ?;",
            (claim_id,),
        ).fetchone()
        last_event_id = int(ev_row["last_id"]) if (ev_row and ev_row["last_id"] is not None) else None

    report_hash = compute_snapshot_hash(snapshot)

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO reports (claim_id, report_hash, last_event_id, issued_by, issued_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (claim_id, report_hash, last_event_id, issued_by, now_utc),
        )
        conn.commit()

    return True, report_hash


def verify_report(claim_id: int) -> dict:
    """Verify the latest stored evidence snapshot hash and return separate audit chain hash."""
    with get_connection() as conn:
        report_row = conn.execute(
            """
            SELECT * FROM reports
            WHERE claim_id = ?
            ORDER BY id DESC
            LIMIT 1;
            """,
            (claim_id,),
        ).fetchone()

    chain_hash = compute_workflow_chain_hash(claim_id)

    if report_row is None:
        return {
            "status": "Not found",
            "stored_hash": None,
            "recomputed_hash": None,
            "claim_data_hash": compute_claim_data_hash(claim_id),
            "workflow_chain_hash": chain_hash,
            "issued_by": None,
            "issued_at": None,
            "limit_note": HASH_LIMIT_NOTE,
        }

    snapshot = build_claim_snapshot(claim_id)
    if snapshot is None:
        return {
            "status": "Changed",
            "stored_hash": report_row["report_hash"],
            "recomputed_hash": None,
            "claim_data_hash": None,
            "workflow_chain_hash": chain_hash,
            "issued_by": report_row["issued_by"],
            "issued_at": report_row["issued_at"],
            "limit_note": HASH_LIMIT_NOTE,
        }

    recomputed = compute_snapshot_hash(snapshot)
    claim_data_hash = hashlib.sha256(
        json.dumps(snapshot["claim"], sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    ).hexdigest()
    status = "Genuine" if recomputed == report_row["report_hash"] else "Changed"

    return {
        "status": status,
        "stored_hash": report_row["report_hash"],
        "recomputed_hash": recomputed,
        "claim_data_hash": claim_data_hash,
        "workflow_chain_hash": chain_hash,
        "issued_by": report_row["issued_by"],
        "issued_at": report_row["issued_at"],
        "limit_note": HASH_LIMIT_NOTE,
    }


def log_and_seal_event(claim_id: int, actor: str, action: str, note: str = "") -> str:
    """Write an audit event to claim_events and update the latest report anchor (last_event_id)."""
    ev_id = add_claim_event(
        claim_id=claim_id,
        actor=actor,
        action=action,
        note=note,
        created_at=utc_now_iso(),
    )
    # Only record/update the evidence report hash reference without breaking evidence-hash checks.
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id, report_hash FROM reports WHERE claim_id = ? ORDER BY id DESC LIMIT 1;",
            (claim_id,),
        ).fetchone()
        if existing is not None:
            conn.execute(
                "UPDATE reports SET last_event_id = ? WHERE id = ?;",
                (ev_id, existing["id"]),
            )
            conn.commit()
            return str(existing["report_hash"])
    _, report_hash = issue_report_hash(claim_id=claim_id, issued_by=actor)
    return report_hash


def generate_report_qr_png(claim_id: int, report_hash: str) -> bytes:
    """Generate a QR code PNG encoding the claim ID and combined evidence snapshot SHA-256 hash."""
    import qrcode

    payload = json.dumps({"claim_id": int(claim_id), "report_hash": report_hash}, sort_keys=True)
    qr = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=5, border=2)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#1B4332", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_claim_pdf_bytes(claim_id: int) -> Optional[bytes]:
    """Generate a complete tamper-evident PDF evidence dossier for a claim using ReportLab."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import (
        Image as RLImage,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    with get_connection() as conn:
        claim_row = conn.execute(
            """
            SELECT c.*, u.name AS farmer_name, u.phone AS farmer_phone
            FROM claims c
            JOIN users u ON u.id = c.farmer_id
            WHERE c.id = ?;
            """,
            (claim_id,),
        ).fetchone()
        if claim_row is None:
            return None
        claim = dict(claim_row)

        photos = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM photos WHERE claim_id = ? ORDER BY id ASC;", (claim_id,)
            ).fetchall()
        ]
        payout_row = conn.execute(
            "SELECT * FROM payouts WHERE claim_id = ? ORDER BY id DESC LIMIT 1;", (claim_id,)
        ).fetchone()
        payout = dict(payout_row) if payout_row else None

    history = get_stage_history(claim_id)
    verification = verify_report(claim_id)
    report_hash = verification.get("stored_hash") or ""
    if not report_hash:
        ok, new_hash = issue_report_hash(claim_id, "PDF Export System")
        if ok:
            report_hash = new_hash
            verification = verify_report(claim_id)
    claim_data_hash = verification.get("claim_data_hash") or compute_claim_data_hash(claim_id) or "N/A"
    chain_hash = verification.get("workflow_chain_hash") or ""

    score_val = int(claim.get("evidence_score") or 0)
    weather_st = claim.get("weather_status")
    trust_band = classify_trust_band(score_val, weather_st)
    weather_capped = score_val >= 75 and weather_st == "Contradicted"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        rightMargin=1.5 * cm,
        leftMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title=f"HarvestProof Claim #{claim_id} Evidence Report",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "HPTitle",
        parent=styles["Heading1"],
        textColor=colors.HexColor("#1B4332"),
        fontSize=18,
        spaceAfter=4,
    )
    h2_style = ParagraphStyle(
        "HPH2",
        parent=styles["Heading2"],
        textColor=colors.HexColor("#1B4332"),
        fontSize=12,
        spaceBefore=10,
        spaceAfter=4,
    )
    normal = ParagraphStyle("HPBody", parent=styles["Normal"], fontSize=8.8, leading=11.5)
    small = ParagraphStyle("HPSmall", parent=styles["Normal"], fontSize=7.4, leading=9.5, textColor=colors.HexColor("#4B4036"))

    leaf_dark = colors.HexColor("#1B4332")
    paddy_bg = colors.HexColor("#E6F2E1")
    gold_border = colors.HexColor("#C89B3C")
    cream_bg = colors.HexColor("#FAF6EE")

    story = []
    story.append(Paragraph(f"HarvestProof — Evidence Verification Report (Claim #{claim_id})", title_style))
    story.append(
        Paragraph(
            f"Status: <b>{claim.get('status')}</b> &nbsp;|&nbsp; "
            f"Trust Band: <b>{trust_band}</b> &nbsp;|&nbsp; "
            f"Evidence Hash: <b>{verification.get('status')}</b> &nbsp;|&nbsp; "
            f"Generated: {format_ist(utc_now_iso())}",
            normal,
        )
    )
    story.append(Spacer(1, 0.25 * cm))

    # 1. Claim details table
    story.append(Paragraph("1. Claim Details", h2_style))
    affected = float(claim.get("affected_percent") or 0.0)
    healthy = round(max(0.0, 100.0 - affected), 1)
    claim_rows = [
        ["Farmer", f"{claim.get('farmer_name', '')} ({claim.get('farmer_phone', '')})", "Village / Taluk", str(claim.get("village") or "")],
        ["Crop", str(claim.get("crop") or ""), "Claimed Damage", str(claim.get("claimed_damage") or "")],
        ["Area (acres)", f"{float(claim.get('area_acres') or 0):.2f}", "Damage Date", str(claim.get("event_date") or "")],
        ["Coordinates", f"{claim.get('latitude')}, {claim.get('longitude')}", "72h Report Status", str(claim.get("report_status") or "N/A")],
        ["Submitted (IST)", format_ist(claim.get("created_at")), "Healthy / Non-Green Share", f"{healthy:.1f}% healthy / {affected:.1f}% non-green"],
        ["Farmer Notes", str(claim.get("description") or "—"), "Locked Final Decision", "Yes" if int(claim.get("final_decision_locked") or 0) == 1 else "No"],
    ]
    t_claim = Table(claim_rows, colWidths=[3.0 * cm, 6.0 * cm, 3.6 * cm, 5.4 * cm])
    t_claim.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), paddy_bg),
                ("BACKGROUND", (2, 0), (2, -1), paddy_bg),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C1D9B8")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_claim)

    # 2. AI, Weather, Duplicate & Evidence Score (Linear Probe row removed from PDF per Step 2)
    story.append(Paragraph("2. AI Result, Weather Check, Duplicate Scan & Evidence Score", h2_style))
    ai_line = f"{claim.get('ai_damage') or 'Unavailable'} ({float(claim.get('ai_confidence') or 0):.0%})"
    if claim.get("ai_override_label"):
        ai_line += f" | Officer Override: {claim.get('ai_override_label')} ({claim.get('ai_overridden_by') or ''}: {claim.get('ai_override_reason') or ''})"
    score_line = f"{score_val}/100 ({trust_band} Trust)"
    if weather_capped:
        score_line += " — Trust band capped at Medium because weather check contradicted the claim."
    summary_rows = [
        ["Original CLIP AI Result", ai_line],
        ["Evidence Confidence Score", score_line],
        ["Weather Check (Open-Meteo)", f"{weather_st or 'Unavailable'} — {claim.get('weather_note') or ''}"],
        ["Duplicate Photos Flagged", str(int(claim.get("duplicate_count") or 0))],
        ["Healthy Share Indicator", f"{healthy:.1f}% healthy green / {affected:.1f}% non-green (indicator only, NOT severity/yield)"],
    ]
    t_sum = Table(summary_rows, colWidths=[5.0 * cm, 13.0 * cm])
    t_sum.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), cream_bg),
                ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("GRID", (0, 0), (-1, -1), 0.4, gold_border),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(t_sum)

    if weather_capped:
        story.append(
            Paragraph(
                "<i>Note: Numeric score is >= 75, but trust band is capped at <b>Medium</b> because Open-Meteo "
                "weather data contradicted the claimed damage type. Officer verification is required.</i>",
                small,
            )
        )

    raw_breakdown = claim.get("score_breakdown")
    if raw_breakdown:
        try:
            b_items = json.loads(raw_breakdown)
            b_rows = [["Component", "Points", "Cap", "Detail"]] + [
                [str(b.get("component", "")), str(b.get("points", "")), str(b.get("max_or_cap", "")), str(b.get("detail", ""))]
                for b in b_items
            ]
            t_brk = Table(b_rows, colWidths=[4.8 * cm, 1.6 * cm, 2.0 * cm, 9.6 * cm])
            t_brk.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), leaf_dark),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CCCCCC")),
                        ("PADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            story.append(Spacer(1, 0.15 * cm))
            story.append(t_brk)
        except Exception:
            pass

    # 3. Evidence Photos & SHA-256 Hashes
    story.append(Paragraph("3. Field Evidence Photos & SHA-256 Hashes", h2_style))
    photo_cells = []
    for p in photos[:10]:
        img_path = Path(p.get("file_path") or "")
        p_sha = p.get("sha256_hash") or _file_sha256(str(img_path))
        cap = (
            f"<b>{p.get('label', 'Photo')}</b> (R{p.get('round_number') or 1})<br/>"
            f"AI: {p.get('ai_label', 'N/A')} ({float(p.get('ai_confidence') or 0):.0%})<br/>"
            f"Note: {str(p.get('quality_note') or 'OK')[:80]}<br/>"
            f"SHA-256: {p_sha[:16]}..."
        )
        if img_path.is_file():
            try:
                rl_img = RLImage(str(img_path), width=4.0 * cm, height=2.9 * cm)
                photo_cells.append([rl_img, Paragraph(cap, small)])
            except Exception:
                photo_cells.append([Paragraph("[Image unreadable]", small), Paragraph(cap, small)])
        else:
            photo_cells.append([Paragraph("[Missing file]", small), Paragraph(cap, small)])

    if photo_cells:
        p_grid_rows = []
        for i in range(0, len(photo_cells), 2):
            left = photo_cells[i]
            right = photo_cells[i + 1] if i + 1 < len(photo_cells) else ["", ""]
            p_grid_rows.append(
                [
                    Table([left], colWidths=[4.2 * cm, 4.6 * cm]),
                    Table([right], colWidths=[4.2 * cm, 4.6 * cm]) if right != ["", ""] else "",
                ]
            )
        t_photos = Table(p_grid_rows, colWidths=[9.0 * cm, 9.0 * cm])
        t_photos.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#D8CEBC")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("PADDING", (0, 0), (-1, -1), 2),
                ]
            )
        )
        story.append(t_photos)
    else:
        story.append(Paragraph("No photos attached to this claim.", normal))

    # 4. Stage Timeline
    story.append(Paragraph("4. Stage Timeline", h2_style))
    if history:
        st_rows = [["Time (IST)", "From", "To", "Actor", "Reason"]] + [
            [
                format_ist(h.get("created_at")),
                str(h.get("from_status") or "—"),
                str(h.get("to_status") or ""),
                str(h.get("actor") or ""),
                str(h.get("reason") or ""),
            ]
            for h in history
        ]
        t_hist = Table(st_rows, colWidths=[3.3 * cm, 3.0 * cm, 3.2 * cm, 3.5 * cm, 5.0 * cm])
        t_hist.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), leaf_dark),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 7.2),
                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CCCCCC")),
                    ("PADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        story.append(t_hist)
    else:
        story.append(Paragraph(f"Current stage: {claim.get('status')} (Submitted {format_ist(claim.get('created_at'))})", normal))

    # 5. Payout Status (Simulated)
    story.append(Paragraph("5. Payout Status (SIMULATED)", h2_style))
    if payout:
        masked = f"XXXXXX{payout.get('last_four_digits')}" if payout.get("last_four_digits") else "Not saved"
        p_rows = [
            ["Status", str(payout.get("status") or ""), "Approved Amount", f"INR {float(payout.get('approved_amount') or 0):,.2f}"],
            ["Masked Bank", f"{payout.get('bank_name') or ''} ({masked})", "IFSC", str(payout.get("ifsc") or "—")],
            ["Simulated Txn Ref", str(payout.get("transaction_ref") or "—"), "Simulated Paid At", format_ist(payout.get("simulated_paid_at")) if payout.get("simulated_paid_at") else "—"],
        ]
        t_pay = Table(p_rows, colWidths=[3.2 * cm, 5.8 * cm, 3.3 * cm, 5.7 * cm])
        t_pay.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (0, -1), cream_bg),
                    ("BACKGROUND", (2, 0), (2, -1), cream_bg),
                    ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                    ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, gold_border),
                    ("PADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(t_pay)
    else:
        story.append(Paragraph("No payout record created yet.", normal))
    story.append(Paragraph("<i>Simulated - a real deployment would connect to a bank / DBT API.</i>", small))

    # 6. Cryptographic Seal & QR Code
    story.append(Paragraph("6. Tamper-Evident Evidence Hash, Audit Chain & Verification QR", h2_style))
    qr_png = generate_report_qr_png(claim_id, report_hash)
    qr_img = RLImage(io.BytesIO(qr_png), width=3.1 * cm, height=3.1 * cm)
    hash_text = (
        f"<b>Claim ID:</b> #{claim_id}<br/>"
        f"<b>Evidence Verification Status:</b> {verification.get('status')}<br/>"
        f"<b>Claim Data SHA-256:</b> {claim_data_hash}<br/>"
        f"<b>Evidence Snapshot SHA-256 (v2):</b> {report_hash}<br/>"
        f"<b>Workflow Audit Trail Chain SHA-256:</b> {chain_hash}<br/>"
        f"<b>Issued By:</b> {verification.get('issued_by') or 'N/A'} at {format_ist(verification.get('issued_at'))}<br/><br/>"
        f"{HASH_LIMIT_NOTE}<br/>"
        f"Weather data by Open-Meteo.com"
    )
    t_qr = Table([[qr_img, Paragraph(hash_text, small)]], colWidths=[3.5 * cm, 14.5 * cm])
    t_qr.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), paddy_bg),
                ("BOX", (0, 0), (-1, -1), 0.8, leaf_dark),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(t_qr)

    doc.build(story)
    return buf.getvalue()
