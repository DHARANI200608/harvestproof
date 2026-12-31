"""Explainable Evidence Confidence Score (0-100) with point-by-point breakdown."""

from collections import Counter

SCORE_DESIGN_NOTE = (
    "These point weights are explicit HarvestProof design choices, not empirically fitted probabilities. "
    "The score summarizes risk signals to guide officer triage—it is never proof of fraud or loss."
)


def classify_trust_band(score: int, weather_status: str | None = None) -> str:
    """Map clamped 0-100 score to High (>=75), Medium (50-74), or Low (<50).

    If the Open-Meteo weather check contradicts the claim, the band is capped at Medium
    so officers never see a green High Trust box on a claim with a weather red flag.
    """
    if score >= 75:
        band = "High"
    elif score >= 50:
        band = "Medium"
    else:
        band = "Low"
    if band == "High" and weather_status == "Contradicted":
        return "Medium"
    return band


def compute_evidence_score(
    claimed_damage: str,
    per_photo_ai: dict[str, dict],
    duplicate_photo_count: int,
    weather_status: str,
    report_status: str,
    expected_photo_count: int = 5,
) -> dict:
    """Compute the 0-100 Evidence Confidence Score and transparent breakdown."""
    claimed_norm = claimed_damage.strip().lower()
    available_results = [res for res in per_photo_ai.values() if res.get("available")]
    checked_count = len(available_results)
    total_photos_present = len(per_photo_ai)

    # 1. Photos match the claimed damage type (max 30 pts)
    if checked_count > 0:
        matching_count = sum(
            1 for res in available_results if str(res.get("label", "")).lower() == claimed_norm
        )
        match_pts = round(30.0 * (matching_count / expected_photo_count), 1)
        match_detail = f"{matching_count}/{checked_count} AI-checked photos match '{claimed_damage}'."
    else:
        match_pts = 0.0
        match_detail = "AI unavailable; 0 points awarded for claim match."

    # 2. Photos agree with each other (max 30 pts)
    if checked_count > 0:
        labels = [str(res.get("label", "")).lower() for res in available_results]
        majority_label, majority_count = Counter(labels).most_common(1)[0]
        agree_pts = round(30.0 * (majority_count / expected_photo_count), 1)
        agree_detail = f"{majority_count}/{checked_count} photos agree on '{majority_label}'."
    else:
        agree_pts = 0.0
        agree_detail = "AI unavailable; 0 points awarded for inter-photo agreement."

    # 3. Mean AI confidence (max 25 pts)
    if checked_count > 0:
        mean_conf = sum(float(res.get("confidence", 0.0)) for res in available_results) / checked_count
        conf_pts = round(25.0 * mean_conf, 1)
        conf_detail = f"Mean CLIP confidence across {checked_count} photos is {mean_conf:.0%}."
    else:
        conf_pts = 0.0
        conf_detail = "AI unavailable; 0 points awarded for AI confidence."

    # 4. All 5 guided photos checked (15 pts)
    if total_photos_present >= expected_photo_count and checked_count >= expected_photo_count:
        complete_pts = 15.0
        complete_detail = f"All {expected_photo_count} guided photos checked."
    elif total_photos_present >= expected_photo_count:
        complete_pts = 5.0
        complete_detail = (
            f"All {expected_photo_count} photos uploaded, but AI checked {checked_count}/{expected_photo_count}."
        )
    else:
        complete_pts = 0.0
        complete_detail = f"Only {total_photos_present}/{expected_photo_count} guided photos present."

    # Penalties
    dup_penalty = -float(min(45, max(0, duplicate_photo_count) * 15))
    dup_detail = (
        f"{duplicate_photo_count} duplicate/reused photo(s) flagged (-15 each, max -45)."
        if duplicate_photo_count > 0
        else "No duplicate or reused photos flagged."
    )

    if weather_status == "Contradicted":
        weather_penalty = -20.0
        weather_detail = "Open-Meteo rainfall contradicts claimed damage type."
    else:
        weather_penalty = 0.0
        weather_detail = f"Weather check status: {weather_status}."

    if report_status == "Late":
        late_penalty = -10.0
        late_detail = "Submitted after the 72-hour reporting window."
    else:
        late_penalty = 0.0
        late_detail = f"Reporting window status: {report_status}."

    raw_total = (
        match_pts
        + agree_pts
        + conf_pts
        + complete_pts
        + dup_penalty
        + weather_penalty
        + late_penalty
    )
    clamped_score = int(round(max(0.0, min(100.0, raw_total))))
    band = classify_trust_band(clamped_score, weather_status)

    breakdown = [
        {"component": "Photos match claimed damage", "points": match_pts, "max_or_cap": "+30", "detail": match_detail},
        {"component": "Photos agree with each other", "points": agree_pts, "max_or_cap": "+30", "detail": agree_detail},
        {"component": "AI confidence", "points": conf_pts, "max_or_cap": "+25", "detail": conf_detail},
        {"component": "All 5 photos checked", "points": complete_pts, "max_or_cap": "+15", "detail": complete_detail},
        {"component": "Duplicate photo penalty", "points": dup_penalty, "max_or_cap": "-45 max", "detail": dup_detail},
        {"component": "Weather contradiction penalty", "points": weather_penalty, "max_or_cap": "-20", "detail": weather_detail},
        {"component": "Late report penalty", "points": late_penalty, "max_or_cap": "-10", "detail": late_detail},
    ]

    return {
        "score": clamped_score,
        "raw_total": round(raw_total, 1),
        "band": band,
        "breakdown": breakdown,
        "design_note": SCORE_DESIGN_NOTE,
    }
