"""New HarvestProof features: Storm-Ready Baselines, TNAU Advisories, Damage Progression, and Coach."""

import json
from datetime import date
from pathlib import Path
from typing import Optional

from PIL import Image

from ai_model import predict_photo_zeroshot
from database import add_audit_log, get_connection
from deadline import utc_now_iso
from quality import REQUIRED_SLOTS, check_submission_photos
from region import analyze_region

UPLOADS_DIR = Path(__file__).resolve().parent / "uploads"
BASELINES_DIR = UPLOADS_DIR / "baselines"

NO_ADVISORY_MESSAGE = "No advisory entry available - contact your local agriculture officer."


# ---------------------------------------------------------------------------
# 1. Storm-Ready Baseline
# ---------------------------------------------------------------------------

def save_baseline_record(
    farmer_id: int,
    farmer_name: str,
    crop: str,
    village: str,
    latitude: float,
    longitude: float,
    area_acres: float,
    notes: str,
    images: list[Image.Image],
    forecast_rain_mm: float = 0.0,
) -> tuple[bool, int, str]:
    """Save pre-storm healthy field baseline photos to disk and the baselines table."""
    if not images:
        return False, 0, "Upload or capture at least one healthy field baseline photo."

    now_utc = utc_now_iso()
    ts_slug = now_utc.replace(":", "").replace("-", "")
    farmer_dir = BASELINES_DIR / f"farmer_{farmer_id}_{ts_slug}"
    farmer_dir.mkdir(parents=True, exist_ok=True)

    saved_paths: list[str] = []
    for idx, img in enumerate(images[:5], start=1):
        out_path = farmer_dir / f"baseline_{idx}.jpg"
        img.convert("RGB").save(out_path, format="JPEG", quality=90)
        saved_paths.append(str(out_path))

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO baselines (
                farmer_id, crop, village, latitude, longitude, area_acres,
                notes, photo_paths, forecast_rain_mm, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                farmer_id,
                crop.strip(),
                village.strip(),
                latitude,
                longitude,
                area_acres,
                notes.strip(),
                json.dumps(saved_paths),
                float(forecast_rain_mm),
                now_utc,
            ),
        )
        conn.commit()
        baseline_id = int(cur.lastrowid)

    add_audit_log(
        farmer_name,
        "farmer",
        "BASELINE_SAVED",
        "baselines",
        baseline_id,
        f"{crop} in {village}, {len(saved_paths)} photo(s), forecast={forecast_rain_mm:.1f}mm",
    )
    return True, baseline_id, f"Baseline #{baseline_id} saved with {len(saved_paths)} photo(s)."


def get_farmer_baselines(farmer_id: int) -> list[dict]:
    """Return all saved Storm-Ready Baselines for a farmer, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM baselines WHERE farmer_id = ? ORDER BY id DESC;",
            (farmer_id,),
        ).fetchall()
    result = []
    for r in rows:
        item = dict(r)
        try:
            item["photo_paths_list"] = json.loads(item.get("photo_paths") or "[]")
        except Exception:
            item["photo_paths_list"] = []
        result.append(item)
    return result


def get_baseline_by_id(baseline_id: int) -> Optional[dict]:
    """Fetch a single baseline record by ID."""
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM baselines WHERE id = ?;", (baseline_id,)).fetchone()
    if row is None:
        return None
    item = dict(row)
    try:
        item["photo_paths_list"] = json.loads(item.get("photo_paths") or "[]")
    except Exception:
        item["photo_paths_list"] = []
    return item


def link_baseline_to_claim(baseline_id: int, claim_id: int) -> None:
    """Link a saved baseline to a submitted claim (both tables)."""
    with get_connection() as conn:
        conn.execute("UPDATE baselines SET linked_claim_id = ? WHERE id = ?;", (claim_id, baseline_id))
        conn.execute("UPDATE claims SET baseline_id = ? WHERE id = ?;", (baseline_id, claim_id))
        conn.commit()


# ---------------------------------------------------------------------------
# 2. Evidence Coach Completeness Check (wraps existing quality.py)
# ---------------------------------------------------------------------------

def check_submission_completeness(
    slot_images: dict[str, tuple[Image.Image, Optional[bytes]]],
    event_date_val: Optional[date],
    latitude: Optional[float],
    longitude: Optional[float],
    village: str = "",
    lang: str = "en",
) -> dict:
    """Plain-language pre-submit checklist covering photo count, angles, lighting/blur, date, and location."""
    base_report = check_submission_photos(slot_images, lang=lang)
    checklist: list[dict] = []

    present_count = sum(1 for s in REQUIRED_SLOTS if s in slot_images and slot_images[s] is not None)
    missing_slots = [s for s in REQUIRED_SLOTS if s not in slot_images or slot_images[s] is None]

    checklist.append(
        {
            "item": "Photo count & angles",
            "ok": present_count == len(REQUIRED_SLOTS),
            "message": (
                f"All {len(REQUIRED_SLOTS)} angles ready ({', '.join(REQUIRED_SLOTS)})."
                if present_count == len(REQUIRED_SLOTS)
                else f"{present_count}/{len(REQUIRED_SLOTS)} photos added. Missing: {', '.join(missing_slots)}."
            ),
        }
    )

    quality_issues = [w for w in base_report["warnings"] if "Close-up" not in w or present_count == len(REQUIRED_SLOTS)]
    checklist.append(
        {
            "item": "Lighting, clarity & sharpness",
            "ok": len(base_report["warnings"]) == 0 and present_count > 0,
            "message": (
                "All uploaded photos look clear and well-lit."
                if (len(base_report["warnings"]) == 0 and present_count > 0)
                else (
                    "Upload photos to check brightness, blur, and resolution."
                    if present_count == 0
                    else f"{len(base_report['warnings'])} warning(s): check the guidance boxes below."
                )
            ),
        }
    )

    date_ok = event_date_val is not None and event_date_val <= date.today()
    checklist.append(
        {
            "item": "Damage date",
            "ok": date_ok,
            "message": (
                f"Damage date set to {event_date_val.isoformat()}."
                if date_ok
                else "Please select a valid damage date (not in the future)."
            ),
        }
    )

    coords_ok = (
        latitude is not None
        and longitude is not None
        and -90.0 <= float(latitude) <= 90.0
        and -180.0 <= float(longitude) <= 180.0
        and bool(village.strip())
    )
    checklist.append(
        {
            "item": "Location & village",
            "ok": coords_ok,
            "message": (
                f"{village.strip()} ({float(latitude):.4f}, {float(longitude):.4f})"
                if coords_ok
                else "Enter your village/taluk and valid latitude/longitude coordinates."
            ),
        }
    )

    base_report["checklist"] = checklist
    base_report["quality_issues"] = quality_issues
    return base_report


# ---------------------------------------------------------------------------
# 3. Recovery-vs-Replanting Advisor (STRICTLY from tnau_advisories table)
# ---------------------------------------------------------------------------

def get_all_tnau_advisories() -> list[dict]:
    """Return all admin-entered TNAU advisory rows."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM tnau_advisories ORDER BY id DESC;").fetchall()
    return [dict(r) for r in rows]


def query_tnau_advisories(
    district: str = "",
    crop: str = "",
    damage_category: str = "",
    growth_stage: str = "",
) -> list[dict]:
    """Query ONLY stored tnau_advisories entries matching provided filters. Never invents advice."""
    clauses = ["1 = 1"]
    params: list[str] = []
    if district.strip() and district.strip().lower() != "any":
        clauses.append("LOWER(TRIM(district)) = LOWER(TRIM(?))")
        params.append(district.strip())
    if crop.strip() and crop.strip().lower() != "any":
        clauses.append("LOWER(TRIM(crop)) = LOWER(TRIM(?))")
        params.append(crop.strip())
    if damage_category.strip() and damage_category.strip().lower() != "any":
        clauses.append("LOWER(TRIM(damage_category)) = LOWER(TRIM(?))")
        params.append(damage_category.strip())
    if growth_stage.strip() and growth_stage.strip().lower() != "any":
        clauses.append("LOWER(TRIM(growth_stage)) = LOWER(TRIM(?))")
        params.append(growth_stage.strip())

    sql = f"SELECT * FROM tnau_advisories WHERE {' AND '.join(clauses)} ORDER BY source_date DESC, id DESC;"
    with get_connection() as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [dict(r) for r in rows]


def add_tnau_advisory(
    district: str,
    crop: str,
    damage_category: str,
    growth_stage: str,
    recovery_considerations: str,
    replanting_considerations: str,
    monitoring_notes: str,
    source_citation: str,
    source_date: str,
    admin_name: str,
) -> tuple[bool, str]:
    """Insert a verified TNAU advisory entry with mandatory source citation and date."""
    required = [district, crop, damage_category, growth_stage, recovery_considerations, replanting_considerations, source_citation, source_date]
    if any(not str(x).strip() for x in required):
        return False, "All required fields including source citation and source date must be filled."

    now_utc = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO tnau_advisories (
                district, crop, damage_category, growth_stage,
                recovery_considerations, replanting_considerations, monitoring_notes,
                source_citation, source_date, updated_by, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                district.strip(),
                crop.strip(),
                damage_category.strip(),
                growth_stage.strip(),
                recovery_considerations.strip(),
                replanting_considerations.strip(),
                monitoring_notes.strip(),
                source_citation.strip(),
                source_date.strip(),
                admin_name,
                now_utc,
            ),
        )
        conn.commit()
        row_id = int(cur.lastrowid)

    add_audit_log(
        admin_name,
        "admin",
        "TNAU_ADVISORY_ADDED",
        "tnau_advisories",
        row_id,
        f"{district} / {crop} / {damage_category} ({source_citation}, {source_date})",
    )
    return True, f"Advisory entry #{row_id} added."


def update_tnau_advisory(
    advisory_id: int,
    district: str,
    crop: str,
    damage_category: str,
    growth_stage: str,
    recovery_considerations: str,
    replanting_considerations: str,
    monitoring_notes: str,
    source_citation: str,
    source_date: str,
    admin_name: str,
) -> tuple[bool, str]:
    """Edit an existing TNAU advisory entry and record in audit_log."""
    required = [district, crop, damage_category, growth_stage, recovery_considerations, replanting_considerations, source_citation, source_date]
    if any(not str(x).strip() for x in required):
        return False, "All required fields including source citation and source date must be filled."

    now_utc = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE tnau_advisories
            SET district = ?, crop = ?, damage_category = ?, growth_stage = ?,
                recovery_considerations = ?, replanting_considerations = ?, monitoring_notes = ?,
                source_citation = ?, source_date = ?, updated_by = ?, updated_at = ?
            WHERE id = ?;
            """,
            (
                district.strip(),
                crop.strip(),
                damage_category.strip(),
                growth_stage.strip(),
                recovery_considerations.strip(),
                replanting_considerations.strip(),
                monitoring_notes.strip(),
                source_citation.strip(),
                source_date.strip(),
                admin_name,
                now_utc,
                advisory_id,
            ),
        )
        conn.commit()
        if cur.rowcount == 0:
            return False, "Advisory entry not found."

    add_audit_log(
        admin_name,
        "admin",
        "TNAU_ADVISORY_UPDATED",
        "tnau_advisories",
        advisory_id,
        f"{district} / {crop} / {damage_category} ({source_citation}, {source_date})",
    )
    return True, f"Advisory entry #{advisory_id} updated."


def delete_tnau_advisory(advisory_id: int, admin_name: str) -> tuple[bool, str]:
    """Delete an advisory entry and audit the removal."""
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM tnau_advisories WHERE id = ?;", (advisory_id,))
        conn.commit()
        if cur.rowcount == 0:
            return False, "Advisory entry not found."
    add_audit_log(admin_name, "admin", "TNAU_ADVISORY_DELETED", "tnau_advisories", advisory_id, "Removed by admin")
    return True, f"Advisory entry #{advisory_id} deleted."


# ---------------------------------------------------------------------------
# 4. Damage Progression (followups table)
# ---------------------------------------------------------------------------

def add_followup_photo(
    claim_id: int,
    farmer_id: int,
    farmer_name: str,
    image: Image.Image,
    notes: str = "",
) -> tuple[bool, dict, str]:
    """Save a follow-up photo, run CLIP + region analysis, and record progression over time."""
    claim_dir = UPLOADS_DIR / f"claim_{claim_id}"
    claim_dir.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        cnt = int(conn.execute("SELECT COUNT(*) FROM followups WHERE claim_id = ?;", (claim_id,)).fetchone()[0])
    out_path = claim_dir / f"followup_{cnt + 1}.jpg"
    rgb_img = image.convert("RGB")
    rgb_img.save(out_path, format="JPEG", quality=90)

    ai_res = predict_photo_zeroshot(rgb_img)
    reg_res = analyze_region(rgb_img)
    now_utc = utc_now_iso()

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO followups (
                claim_id, farmer_id, file_path, notes, ai_label,
                ai_confidence, affected_percent, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                claim_id,
                farmer_id,
                str(out_path),
                notes.strip(),
                str(ai_res.get("label", "Unavailable")),
                float(ai_res.get("confidence", 0.0)),
                float(reg_res["affected_percent"]),
                now_utc,
            ),
        )
        conn.commit()
        f_id = int(cur.lastrowid)

    record = {
        "id": f_id,
        "claim_id": claim_id,
        "file_path": str(out_path),
        "notes": notes.strip(),
        "ai_label": str(ai_res.get("label", "Unavailable")),
        "ai_confidence": float(ai_res.get("confidence", 0.0)),
        "affected_percent": float(reg_res["affected_percent"]),
        "created_at": now_utc,
    }
    add_audit_log(
        farmer_name,
        "farmer",
        "FOLLOWUP_ADDED",
        "followups",
        f_id,
        f"Claim #{claim_id}: affected={record['affected_percent']:.1f}%, AI={record['ai_label']}",
    )
    return True, record, f"Follow-up #{f_id} saved (Affected-area indicator: {record['affected_percent']:.1f}%, AI: {record['ai_label']})."


def get_claim_followups(claim_id: int) -> list[dict]:
    """Return chronological follow-up progression rows for a claim."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM followups WHERE claim_id = ? ORDER BY id ASC;",
            (claim_id,),
        ).fetchall()
    return [dict(r) for r in rows]
