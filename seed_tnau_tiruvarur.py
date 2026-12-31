"""Seed tnau_advisories with Thiruvarur paddy entries from TN14-Thiruvarur 3.2.2011.pdf.

All pesticide and chemical spray lines (e.g., Carbofuran 3G, Prophenophos, Kocide,
Propiconozole, Dimethoate, Phosphamidon, Endosulfan) are excluded on purpose.
Safe to run more than once (idempotent).
"""

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "harvestproof.db"

DISTRICT = "Thiruvarur"
CROP = "Paddy"
SOURCE_DATE = "2011"

CITATION_FLOOD = (
    "TNAU / ICAR-CRIDA, Agriculture Contingency Plan for District: Thiruvarur, "
    "file TN14-Thiruvarur 3.2.2011.pdf, Section 2.2 Unusual rains (p.14) and Section 2.3 Floods (p.16)"
)
CITATION_DROUGHT = (
    "TNAU / ICAR-CRIDA, Agriculture Contingency Plan for District: Thiruvarur, "
    "file TN14-Thiruvarur 3.2.2011.pdf, Section 2.1.2 Drought - Irrigated situation (pp.12-13)"
)

NO_RECOVERY = "No recovery measure is listed in the source for this stage."
NO_REPLANT = "No replanting measure is listed in the source for this stage."
VERIFY_NOTE = "Source is a 2011 plan. Confirm current recommendations with your local agriculture officer."

ENTRIES = [
    {
        "damage_category": "Flood",
        "growth_stage": "Seedling / nursery",
        "recovery": NO_RECOVERY,
        "replant": "Raised bed nursery and tray nursery. Use sprouted seeds for sowing.",
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Flood",
        "growth_stage": "Vegetative",
        "recovery": (
            "Providing adequate drainage facility to drain out excess water. "
            "Application of urea, gypsum, neemcake and potash at the rate of 22 kg, 18 kg, 4 kg and 17 kg/acre. "
            "Foliar spray of 1% urea + 0.5% ZnSO4."
        ),
        "replant": NO_REPLANT,
        "monitoring": (
            "The source also notes pest and disease management for this stage; chemical sprays are not included here. "
            "Ask the agriculture officer. " + VERIFY_NOTE
        ),
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Flood",
        "growth_stage": "Reproductive",
        "recovery": "Providing adequate drainage facility to drain out excess water.",
        "replant": NO_REPLANT,
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Flood",
        "growth_stage": "Maturity / post-harvest",
        "recovery": (
            "Providing adequate drainage facility to drain out excess water. "
            "Harvesting at physiological maturity stage. "
            "Drying the seeds at recommended moisture level of 14%."
        ),
        "replant": NO_REPLANT,
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_FLOOD,
    },
    {
        "damage_category": "Drought",
        "growth_stage": "Planting (delayed or limited canal water)",
        "recovery": (
            "SRI method of planting to reduce the duration of seedling age. "
            "Direct sown wet seeding by drum seeder. "
            "Aerobic rice cultivation by irrigation of water after disappearance. "
            "Semi dry rice cultivation (line sowing and broadcasting of sprouted seeds in well ploughed soil "
            "based on receipt of rainfall and converted to wetland condition after water released from canal)."
        ),
        "replant": (
            "Use short duration varieties like ADT 36, ADT 37, ADT 38, ADT(R) 48. "
            "Change cropping system to green manure-rice-pulse."
        ),
        "monitoring": VERIFY_NOTE,
        "citation": CITATION_DROUGHT,
    },
    {
        "damage_category": "Drought",
        "growth_stage": "Planting (canal water not released, delayed monsoon)",
        "recovery": "Application of rice micronutrient (IX) mixture.",
        "replant": (
            "Use long duration rice varieties CO(R) 50, CR 1009, BPT 5204 and Improved White Ponni. "
            "Suggested cropping systems: pulse-rice-rice fallow pulse, pulse-rice-gingelly, or pulse-rice-vegetables."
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
                    "seed_tnau_tiruvarur.py",
                    now,
                ),
            )
            added += 1
        conn.commit()
    finally:
        conn.close()
    print(f"Thiruvarur TNAU entries added: {added}, skipped (already present): {skipped}")


if __name__ == "__main__":
    main()
