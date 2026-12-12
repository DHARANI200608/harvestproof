import hashlib
import json
import os

from claims_db import get_all_claims, get_photos, get_events
from database import get_conn

# claim fields that are part of the fingerprint (status is left out on purpose, it changes with every decision)
CLAIM_FIELDS = [
    "id", "farmer_id", "crop", "claimed_damage", "area_acres", "latitude",
    "longitude", "village", "event_date", "ai_damage", "ai_confidence",
    "severity", "weather_status", "weather_note", "created_at",
]


def init_reports():
    conn = get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_id INTEGER NOT NULL,
            report_hash TEXT NOT NULL,
            last_event_id INTEGER NOT NULL,
            issued_by TEXT,
            issued_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (claim_id) REFERENCES claims(id)
        )
    """)
    conn.commit()
    conn.close()


def file_sha256(path):
    """Fingerprint of a photo file. None if the file is missing."""
    if not os.path.exists(path):
        return None
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        digest.update(f.read())
    return digest.hexdigest()


def build_snapshot(claim_id, last_event_id=None):
    """Collects the evidence of one claim. Only events up to last_event_id are included."""
    claim = next((c for c in get_all_claims() if c["id"] == claim_id), None)
    if claim is None:
        return None

    events = get_events(claim_id)
    if last_event_id is not None:
        events = [e for e in events if e["id"] <= last_event_id]

    photos = []
    for p in get_photos(claim_id):
        photos.append({
            "label": p["label"],
            "file_sha256": file_sha256(p["file_path"]),
            "ai_label": p.get("ai_label"),
            "ai_confidence": p.get("ai_confidence"),
            "photo_hash": p.get("photo_hash"),
        })

    return {
        "claim": {key: claim.get(key) for key in CLAIM_FIELDS},
        "photos": photos,
        "events": [
            {
                "id": e["id"],
                "actor": e["actor"],
                "action": e["action"],
                "note": e["note"],
                "created_at": e["created_at"],
            }
            for e in events
        ],
    }


def compute_hash(snapshot):
    text = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def issue_report(claim_id, issued_by):
    """Fingerprints the claim as it is now and saves the fingerprint."""
    init_reports()
    events = get_events(claim_id)
    last_event_id = max([e["id"] for e in events], default=0)

    snapshot = build_snapshot(claim_id, last_event_id)
    if snapshot is None:
        return None
    report_hash = compute_hash(snapshot)

    conn = get_conn()
    existing = conn.execute(
        "SELECT * FROM reports WHERE claim_id = ? AND report_hash = ?",
        (claim_id, report_hash),
    ).fetchone()
    if existing is None:
        conn.execute(
            "INSERT INTO reports (claim_id, report_hash, last_event_id, issued_by) VALUES (?, ?, ?, ?)",
            (claim_id, report_hash, last_event_id, issued_by),
        )
        conn.commit()
        existing = conn.execute(
            "SELECT * FROM reports WHERE claim_id = ? AND report_hash = ? ORDER BY id DESC",
            (claim_id, report_hash),
        ).fetchone()
    conn.close()
    return dict(existing)


def verify_report(claim_id, report_hash):
    """Checks a fingerprint. Status is Genuine, Changed or Not found."""
    init_reports()
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM reports WHERE claim_id = ? AND report_hash = ? ORDER BY id DESC",
        (claim_id, report_hash),
    ).fetchone()
    conn.close()

    if row is None:
        return {"status": "Not found", "issued_by": None, "issued_at": None}

    snapshot = build_snapshot(claim_id, row["last_event_id"])
    current = compute_hash(snapshot) if snapshot else None
    status = "Genuine" if current == report_hash else "Changed"
    return {"status": status, "issued_by": row["issued_by"], "issued_at": row["issued_at"]}