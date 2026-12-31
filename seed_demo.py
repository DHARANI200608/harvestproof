"""Seed local demo claims into HarvestProof for UI walkthroughs (no scraping)."""

import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ai_model import assess_claim_photos
from claims_db import record_insurer_decision, record_officer_decision
from database import (
    add_claim_event,
    add_photo_record,
    create_claim_record,
    get_connection,
    init_db,
    update_claim_analysis,
)
from deadline import evaluate_deadline, utc_now_iso
from duplicates import compute_dhash, summarize_claim_duplicates
from evidence import issue_report_hash
from probe import DATASET_DIR, IMAGE_EXTENSIONS, predict_claim_probe
from quality import REQUIRED_SLOTS, check_submission_photos
from region import analyze_region
from scoring import compute_evidence_score
from seed_users import seed_default_users
from weather import check_weather_support

UPLOADS_DIR = Path(__file__).resolve().parent / "uploads"


def _make_synthetic_demo_image(style: str, slot_idx: int) -> Image.Image:
    """Create a clearly labeled synthetic field test image when dataset/eval/paddy is empty."""
    rng = np.random.default_rng(100 + slot_idx + hash(style) % 1000)
    w, h = 640, 480
    arr = np.zeros((h, w, 3), dtype=np.uint8)

    # Sky band in top 25%
    arr[:120, :, :] = [165, 200, 235]

    if style == "flood":
        # Muddy brownish-blue waterlogged field
        arr[120:, :, :] = [105, 118, 128]
    elif style == "drought":
        # Dry brown/tan parched field
        arr[120:, :, :] = [170, 140, 92]
    else:
        # Healthy green paddy canopy
        arr[120:, :, :] = [58, 142, 62]

    noise = rng.integers(-18, 19, size=(h, w, 3))
    arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(img)
    draw.rectangle([10, 10, 310, 42], fill=(27, 67, 50))
    draw.text((18, 18), f"SYNTHETIC DEMO ({style.upper()} #{slot_idx})", fill=(255, 255, 255))
    return img


def _load_or_generate_slot_images(cls_name: str, seed_offset: int) -> list[Image.Image]:
    """Use user dataset images if present; otherwise generate labeled synthetic demo images."""
    cls_dir = DATASET_DIR / cls_name
    if cls_dir.exists():
        files = [p for p in sorted(cls_dir.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS]
        if files:
            chosen = [files[(seed_offset + i) % len(files)] for i in range(5)]
            return [Image.open(p).convert("RGB") for p in chosen]
    return [_make_synthetic_demo_image(cls_name, seed_offset * 10 + i) for i in range(1, 6)]


def seed_demo_claims() -> None:
    """Create 4 realistic local demo claims across villages and workflow states."""
    init_db()
    seed_default_users()

    with get_connection() as conn:
        existing_count = int(conn.execute("SELECT COUNT(*) FROM claims;").fetchone()[0])
        if existing_count > 0:
            print(f"[SKIP] Database already has {existing_count} claim(s); skipping demo seeding.")
            return
        farmer_row = conn.execute("SELECT id, name FROM users WHERE role = 'farmer' LIMIT 1;").fetchone()
        if farmer_row is None:
            print("[ERR] No farmer user found.")
            return

    farmer_id = int(farmer_row["id"])
    farmer_name = str(farmer_row["name"])
    today = date.today()

    demo_specs = [
        {
            "crop": "Paddy",
            "damage": "Flood",
            "area": 3.5,
            "lat": 10.7870,
            "lon": 79.1378,
            "village": "Orathanadu",
            "event_date": (today - timedelta(days=1)).isoformat(),
            "img_cls": "flood",
            "note": "Submerged samba paddy near canal overflow.",
            "workflow": "officer_verify",
        },
        {
            "crop": "Paddy",
            "damage": "Drought",
            "area": 2.0,
            "lat": 10.6650,
            "lon": 79.4500,
            "village": "Mannargudi",
            "event_date": (today - timedelta(days=5)).isoformat(),
            "img_cls": "drought",
            "note": "Dry cracked soil and wilted paddy tillers.",
            "workflow": "ai_only",
        },
        {
            "crop": "Paddy",
            "damage": "Flood",
            "area": 1.5,
            "lat": 10.7885,
            "lon": 79.1410,
            "village": "Orathanadu",
            "event_date": (today - timedelta(days=2)).isoformat(),
            "img_cls": "flood",
            "note": "Duplicate-image test demo claim (reuses first claim corner photo).",
            "workflow": "reuse_first",
        },
    ]

    first_claim_images: list[Image.Image] = []

    for idx, spec in enumerate(demo_specs, start=1):
        created_utc = utc_now_iso()
        deadline_info = evaluate_deadline(spec["event_date"], reference_utc_str=created_utc)
        claim_id = create_claim_record(
            farmer_id=farmer_id,
            crop=spec["crop"],
            claimed_damage=spec["damage"],
            area_acres=spec["area"],
            latitude=spec["lat"],
            longitude=spec["lon"],
            village=spec["village"],
            description=spec["note"],
            event_date=spec["event_date"],
            created_at=created_utc,
            report_status=deadline_info["status"],
            deadline_hours_left=deadline_info["hours_remaining"],
        )
        add_claim_event(claim_id, f"Farmer: {farmer_name}", "Submitted", spec["note"], created_utc)

        imgs = _load_or_generate_slot_images(spec["img_cls"], seed_offset=idx * 3)
        if idx == 1:
            first_claim_images = imgs
        if spec["workflow"] == "reuse_first" and first_claim_images:
            imgs[0] = first_claim_images[0]
            imgs[1] = first_claim_images[1]

        slot_payload = {slot: (img, None) for slot, img in zip(REQUIRED_SLOTS, imgs)}
        quality_res = check_submission_photos(slot_payload)
        pil_by_slot = {slot: img for slot, img in zip(REQUIRED_SLOTS, imgs)}
        slot_hashes = {slot: compute_dhash(img) for slot, img in pil_by_slot.items()}

        ai_res = assess_claim_photos(pil_by_slot, spec["damage"])
        probe_res = predict_claim_probe(imgs)

        claim_dir = UPLOADS_DIR / f"claim_{claim_id}"
        claim_dir.mkdir(parents=True, exist_ok=True)
        affected_vals: list[float] = []

        for s_idx, slot in enumerate(REQUIRED_SLOTS, start=1):
            img = pil_by_slot[slot]
            safe_slot = slot.lower().replace(" ", "_").replace("-", "_")
            orig_path = claim_dir / f"{s_idx}_{safe_slot}.jpg"
            img.save(orig_path, format="JPEG", quality=90)

            reg_res = analyze_region(img)
            affected_vals.append(reg_res["affected_percent"])
            overlay_path = claim_dir / f"{s_idx}_{safe_slot}_overlay.png"
            reg_res["overlay_image"].save(overlay_path, format="PNG")

            p_ai = ai_res["per_photo"].get(slot, {})
            add_photo_record(
                claim_id=claim_id,
                file_path=str(orig_path),
                label=slot,
                taken_at=created_utc,
                ai_label=str(p_ai.get("label", "Unavailable")),
                ai_confidence=float(p_ai.get("confidence", 0.0)),
                photo_hash=slot_hashes[slot],
                quality_note=quality_res["per_slot_notes"].get(slot, "OK"),
                photo_role="damage",
                overlay_path=str(overlay_path),
            )

        dup_summary = summarize_claim_duplicates(slot_hashes, current_claim_id=claim_id, current_created_at=created_utc)
        weather_res = check_weather_support(spec["damage"], spec["event_date"], spec["lat"], spec["lon"])
        score_res = compute_evidence_score(
            claimed_damage=spec["damage"],
            per_photo_ai=ai_res["per_photo"],
            duplicate_photo_count=dup_summary["duplicate_photo_count"],
            weather_status=weather_res["status"],
            report_status=deadline_info["status"],
        )

        update_claim_analysis(
            claim_id=claim_id,
            status="AI Checked",
            ai_damage=ai_res["claim_label"],
            ai_confidence=ai_res["claim_confidence"],
            probe_damage=probe_res["label"],
            probe_confidence=probe_res["confidence"],
            affected_percent=round(float(np.mean(affected_vals)), 1),
            weather_status=weather_res["status"],
            weather_note=weather_res["note"],
            evidence_score=score_res["score"],
            score_breakdown=json.dumps(score_res["breakdown"]),
            duplicate_count=dup_summary["duplicate_photo_count"],
        )
        add_claim_event(
            claim_id,
            "HarvestProof System",
            "AI Checked",
            f"Score={score_res['score']}/100 | Weather={weather_res['status']} | Dups={dup_summary['duplicate_photo_count']}",
            utc_now_iso(),
        )
        issue_report_hash(claim_id, "HarvestProof System")

        if spec["workflow"] == "officer_verify":
            record_officer_decision(claim_id, "Agriculture Officer", "Officer Verified", "Demo verified for insurer review.")
        print(f"[OK] Seeded demo claim #{claim_id} ({spec['village']} / {spec['damage']}) — Score {score_res['score']}/100")


if __name__ == "__main__":
    seed_demo_claims()
