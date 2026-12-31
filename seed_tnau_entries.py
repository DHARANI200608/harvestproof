"""Seed tnau_advisories with Thanjavur paddy entries from the TNAU/ICAR contingency plan (TN9-Thanjavur 3.2.2011.pdf).
Pesticide lines are left out on purpose. Safe to run more than once."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "harvestproof.db"

DISTRICT = "Thanjavur"
CROP = "Paddy"
SOURCE_DATE = "2011"

CITATION_FLOOD = (
    "TNAU / ICAR-CRIDA, Agriculture Contingency Plan for District: Thanjavur, "
    "file TN9-Thanjavur 3.2.2011.pdf, Section 2.3 Floods (and 2.2 Unusual rains)"
)
CITATION_DROUGHT = (
    "TNAU / ICAR-CRIDA, Agriculture Contingency Plan for District: Thanjavur, "
    "file TN9-Thanjavur 3.2.2011.pdf, Section 2.1.2 Drought (irrigated situation)"
)

NO_REPLANT = "No replanting measure is listed in the source for this stage."
VERIFY_NOTE = "Source is a 2011 plan. Confirm current recommendations with your local agriculture officer."

ENTRIES = [
    {
        "damage_category": "Flood",
        "growth_stage": "Seedling / nursery",
        "recovery": "Drain out excess water.",
        "replant": (
            "Raise the nursery on raised beds. Use sprouted seeds for direct seeding. "
            "Use short duration varieties, especially ADT 36 and ADT 37."
        ),
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Flood",
        "growth_stage": "Vegetative",
        "recovery": (
            "Drain out excess water. Foliar spray of 2 kg urea with 1 kg ZnSO4 "
            "in 200 litres of water per acre."
        ),
        "replant": NO_REPLANT,
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Flood",
        "growth_stage": "Reproductive",
        "recovery": (
            "Drain out excess water. Apply Pseudomonas fluorescens @ 1 kg mixed with "
            "20 kg sand or FYM for overall disease resistance."
        ),
        "replant": NO_REPLANT,
        "monitoring": (
            "The source also lists pest and disease sprays for this stage. They are not "
            "included here. Ask the agriculture officer. " + VERIFY_NOTE
        ),
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Flood",
        "growth_stage": "Maturity / post-harvest",
        "recovery": (
            "Drain out excess water. Harvest at physiological maturity. "
            "Shift the produce to a safer place and dry it properly."
        ),
        "replant": NO_REPLANT,
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Drought",
        "growth_stage": "Planting (delayed or limited canal water)",
        "recovery": (
            "Raise a community nursery. Use SRI planting, drum seeder or semi-dry rice. "
            "Apply ZnSO4 @ 25 kg/ha mixed with 50 kg dry sand before transplanting."
        ),
        "replant": (
            "Use short duration varieties (ADT 36, ADT 37, ADT 43, ADT(R) 48). "
            "For old delta clay soil the source suggests changing the cropping system: "
            "maize / vegetables / gingelly / green manure crops (Jun-Sep), then rice (Oct-Feb), "
            "then pulses / sunflower / cotton (Feb-May)."
        ),
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_DROUGHT,
    },
    {
        "damage_category": "Drought",
        "growth_stage": "Planting (canal water not released, delayed monsoon)",
        "recovery": (
            "For false smut: treat seed with Pseudomonas fluorescens @ 10 g/kg seed and "
            "dip seedlings in P. fluorescens @ 1 kg/acre."
        ),
        "replant": (
            "Use long duration varieties ADT 44, White Ponni or CO 43. The source suggests "
            "rice (samba) followed by a rainfed pulse or sesamum."
        ),
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_DROUGHT,
    },
]


def main() -> None:
    if not DB_PATH.exists():
        print(f"Database not found: {DB_PATH}")
        return
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    added, skipped = 0, 0
    conn = sqlite3.connect(DB_PATH)
    try:
        for e in ENTRIES:
            exists = conn.execute(
                """
                SELECT 1 FROM tnau_advisories
                WHERE district = ? AND crop = ? AND damage_category = ? AND growth_stage = ?;
                """,
                (DISTRICT, CROP, e["damage_category"], e["growth_stage"]),
            ).fetchone()
            if exists:
                skipped += 1
                continue
            conn.execute(
                """
                INSERT INTO tnau_advisories (
                    district, crop, damage_category, growth_stage,
                    recovery_considerations, replanting_considerations, monitoring_notes,
                    source_citation, source_date, updated_by, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    DISTRICT,
                    CROP,
                    e["damage_category"],
                    e["growth_stage"],
                    e["recovery"],
                    e["replant"],
                    e["monitoring"],
                    e["citation"],
                    SOURCE_DATE,
                    "seed_tnau_entries.py",
                    now,
                ),
            )
            added += 1
        conn.commit()
    finally:
        conn.close()
    print(f"TNAU entries added: {added}, skipped (already present): {skipped}")


if __name__ == "__main__":
    main()
