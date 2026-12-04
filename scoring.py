PENALTY_PER_DUPLICATE = 15
MAX_PENALTY = 45


def compute_score(claim, photos, duplicate_count=0):
    """Evidence Confidence Score (0 to 100). Version 2: AI checks plus a duplicate photo penalty."""
    labels = [p["ai_label"] for p in photos if p.get("ai_label")]
    if len(labels) == 0 or not claim.get("ai_damage"):
        return None

    total = len(labels)
    claimed = claim["claimed_damage"].lower()

    match_share = sum(1 for label in labels if label == claimed) / total
    majority_share = max(labels.count(label) for label in set(labels)) / total
    confidence = claim.get("ai_confidence") or 0
    complete = 1.0 if total >= 5 else total / 5

    parts = [
        ("Photos match the claimed damage", round(match_share * 30), 30),
        ("Photos agree with each other", round(majority_share * 30), 30),
        ("AI confidence", round(confidence * 25), 25),
        ("All 5 photos checked", round(complete * 15), 15),
    ]
    base = sum(part[1] for part in parts)

    penalty = min(duplicate_count * PENALTY_PER_DUPLICATE, MAX_PENALTY)
    if penalty > 0:
        parts.append(("Duplicate photo penalty", -penalty, None))

    score = max(0, base - penalty)

    if score >= 75:
        level = "High"
    elif score >= 50:
        level = "Medium"
    else:
        level = "Low"

    return {"score": score, "level": level, "parts": parts}