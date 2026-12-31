"""Evaluate HarvestProof verification pipeline on ~50 SIMULATED claims."""

import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
from PIL import Image

from ai_model import predict_photo_zeroshot
from deadline import evaluate_deadline
from duplicates import DUPLICATE_HAMMING_THRESHOLD, compute_dhash, hamming_distance
from probe import DATASET_DIR, IMAGE_EXTENSIONS, PROBE_CLASSES
from quality import REQUIRED_SLOTS
from scoring import compute_evidence_score
from weather import check_weather_support

# Thanjavur coordinates used for simulated Open-Meteo weather cross-checks.
SIM_LAT = 10.7870
SIM_LON = 79.1378


def _load_images_by_class(dataset_dir: Path) -> dict[str, list[Path]]:
    """Load available image paths per class from dataset/eval/paddy."""
    by_cls: dict[str, list[Path]] = {c: [] for c in PROBE_CLASSES}
    for cls in PROBE_CLASSES:
        cls_dir = dataset_dir / cls
        if not cls_dir.exists():
            continue
        by_cls[cls] = [
            p for p in sorted(cls_dir.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
        ]
    return by_cls


def _pick_five(paths: list[Path], rng: random.Random) -> list[Path]:
    """Sample 5 photo paths (with replacement only if folder has < 5 photos)."""
    if len(paths) >= 5:
        return rng.sample(paths, 5)
    return [rng.choice(paths) for _ in range(5)]


def run_simulated_claim_eval(dataset_dir: Path = DATASET_DIR) -> None:
    """Build 50 simulated claims from dataset photos and run all real verification checks."""
    print("NOTE: All 50 claims in this evaluation are SIMULATED (claims are simulated).")

    by_cls = _load_images_by_class(dataset_dir)
    if not all(len(by_cls[c]) > 0 for c in PROBE_CLASSES):
        print(
            f"Missing paddy images under '{dataset_dir}'. "
            "Populate healthy/, flood/, and drought/ before running eval_claims.py."
        )
        return

    rng = random.Random(42)

    # Precompute real CLIP zero-shot and real dhash once per unique photo to keep runtime practical.
    photo_ai_cache: dict[Path, dict] = {}
    photo_hash_cache: dict[Path, str] = {}
    for cls in PROBE_CLASSES:
        for path in by_cls[cls]:
            with Image.open(path) as im:
                ai_res = predict_photo_zeroshot(im)
                if not ai_res.get("available"):
                    print(f"Stopping: {ai_res.get('note')}")
                    return
                photo_ai_cache[path] = ai_res
                photo_hash_cache[path] = compute_dhash(im)

    # Weather cache by (claimed_damage, event_date) so Open-Meteo is called once per distinct scenario.
    weather_cache: dict[tuple[str, str], dict] = {}

    def get_weather(damage: str, ev_date: str) -> dict:
        key = (damage, ev_date)
        if key not in weather_cache:
            weather_cache[key] = check_weather_support(damage, ev_date, SIM_LAT, SIM_LON)
        return weather_cache[key]

    # Historical Tamil Nadu reference dates:
    # - Nov 2024 northeast monsoon period vs dry May 2024 period
    flood_monsoon_date = "2024-11-30"
    drought_dry_date = "2024-05-15"

    scenarios: list[tuple[str, str, str, list[Path], int]] = []
    # 15 genuine claims (8 flood, 7 drought), submitted 1 day after event_date
    for i in range(15):
        dmg = "Flood" if i < 8 else "Drought"
        ev_d = flood_monsoon_date if dmg == "Flood" else drought_dry_date
        cls_key = dmg.lower()
        scenarios.append(("genuine", dmg, ev_d, _pick_five(by_cls[cls_key], rng), 1))

    # 7 mixed-damage claims
    for i in range(7):
        dmg = "Flood" if i % 2 == 0 else "Drought"
        ev_d = flood_monsoon_date if dmg == "Flood" else drought_dry_date
        own = by_cls[dmg.lower()]
        other = by_cls["healthy"] + by_cls["drought" if dmg == "Flood" else "flood"]
        chosen = [rng.choice(own), rng.choice(own), rng.choice(other), rng.choice(other), rng.choice(other)]
        scenarios.append(("mixed_damage", dmg, ev_d, chosen, 1))

    # 7 reused-photo claims (reuse photos from earlier genuine claims)
    genuine_pool = [p for sc in scenarios[:15] for p in sc[3]]
    for i in range(7):
        dmg = "Flood" if i % 2 == 0 else "Drought"
        ev_d = flood_monsoon_date if dmg == "Flood" else drought_dry_date
        reused_Subset = [rng.choice(genuine_pool) for _ in range(3)] + [rng.choice(by_cls[dmg.lower()]) for _ in range(2)]
        scenarios.append(("reused_photo", dmg, ev_d, reused_Subset, 1))

    # 7 wrong-damage-type claims (e.g. healthy or drought photos claimed as Flood)
    for i in range(7):
        dmg = "Flood" if i % 2 == 0 else "Drought"
        ev_d = flood_monsoon_date if dmg == "Flood" else drought_dry_date
        wrong_cls = "healthy" if i % 2 == 0 else ("drought" if dmg == "Flood" else "flood")
        scenarios.append(("wrong_damage_type", dmg, ev_d, _pick_five(by_cls[wrong_cls], rng), 1))

    # 7 wrong-weather-date claims (Flood in dry May, or Drought in rainy late-Nov)
    for i in range(7):
        dmg = "Flood" if i % 2 == 0 else "Drought"
        wrong_d = drought_dry_date if dmg == "Flood" else flood_monsoon_date
        scenarios.append(("wrong_weather_date", dmg, wrong_d, _pick_five(by_cls[dmg.lower()], rng), 1))

    # 7 late-report claims (submitted 5 days = 120 hours after event_date)
    for i in range(7):
        dmg = "Flood" if i % 2 == 0 else "Drought"
        ev_d = flood_monsoon_date if dmg == "Flood" else drought_dry_date
        scenarios.append(("late_report", dmg, ev_d, _pick_five(by_cls[dmg.lower()], rng), 5))

    earlier_hashes: list[str] = []
    results: list[dict] = []

    for idx, (scenario_type, dmg, ev_date_str, paths, delay_days) in enumerate(scenarios, start=1):
        slot_ai = {slot: photo_ai_cache[p] for slot, p in zip(REQUIRED_SLOTS, paths)}
        slot_hashes = [photo_hash_cache[p] for p in paths]

        # Real duplicate check: intra-claim + earlier simulated claims
        dup_count = 0
        seen_in_claim: list[str] = []
        for h in slot_hashes:
            matched_earlier = any(hamming_distance(h, old_h) <= DUPLICATE_HAMMING_THRESHOLD for old_h in earlier_hashes)
            matched_intra = any(hamming_distance(h, cur_h) <= DUPLICATE_HAMMING_THRESHOLD for cur_h in seen_in_claim)
            if matched_earlier or matched_intra:
                dup_count += 1
            seen_in_claim.append(h)

        # Only add genuine first-occurrence photos (or all processed claims) after checking earlier claims
        earlier_hashes.extend(slot_hashes)

        ev_dt = date.fromisoformat(ev_date_str)
        sub_dt = datetime(ev_dt.year, ev_dt.month, ev_dt.day, 10, 0, tzinfo=timezone.utc) + timedelta(days=delay_days)
        sub_iso = sub_dt.isoformat().replace("+00:00", "Z")
        deadline_res = evaluate_deadline(ev_date_str, reference_utc_str=sub_iso)

        weather_res = get_weather(dmg, ev_date_str)
        score_res = compute_evidence_score(
            claimed_damage=dmg,
            per_photo_ai=slot_ai,
            duplicate_photo_count=dup_count,
            weather_status=weather_res["status"],
            report_status=deadline_res["status"],
            expected_photo_count=5,
        )

        ai_mismatch = any(res["label"] != dmg.lower() for res in slot_ai.values())
        flagged = (
            score_res["score"] < 75
            or dup_count > 0
            or weather_res["status"] == "Contradicted"
            or deadline_res["status"] == "Late"
            or ai_mismatch
        )

        results.append(
            {
                "claim_num": idx,
                "scenario": scenario_type,
                "claimed_damage": dmg,
                "event_date": ev_date_str,
                "score": score_res["score"],
                "band": score_res["band"],
                "dup_count": dup_count,
                "weather_status": weather_res["status"],
                "deadline_status": deadline_res["status"],
                "ai_mismatch": ai_mismatch,
                "flagged": flagged,
            }
        )

    df = pd.DataFrame(results)
    out_csv = Path(__file__).resolve().parent / "eval_claims_results.csv"
    df.to_csv(out_csv, index=False)

    print("\n=== Simulated Claims Detection Summary (50 Simulated Claims) ===")
    genuine_df = df[df["scenario"] == "genuine"]
    false_flags = int(genuine_df["flagged"].sum())
    print(f"Genuine claims wrongly flagged: {false_flags}/{len(genuine_df)}")

    for sc_type in ("mixed_damage", "reused_photo", "wrong_damage_type", "wrong_weather_date", "late_report"):
        sub = df[df["scenario"] == sc_type]
        caught = int(sub["flagged"].sum())
        missed = len(sub) - caught
        print(f"  {sc_type:<20}: caught {caught}/{len(sub)} | missed {missed}")

    print(f"\nSaved full simulated evaluation table to {out_csv}.")


if __name__ == "__main__":
    run_simulated_claim_eval()
