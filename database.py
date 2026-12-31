"""Database schema, safe additive migrations, auth, and core data helpers for HarvestProof."""

import hashlib
import hmac
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

DB_PATH = Path(__file__).resolve().parent / "harvestproof.db"
VALID_ROLES = ("farmer", "officer", "insurer", "senior_approver", "admin")
PBKDF2_ITERATIONS = 100_000

DEFAULT_CONFIG = [
    ("escalation_amount_threshold", "50000", "Claim amount (INR) at or above which Senior Approver review is required."),
    ("pending_alert_hours", "48", "Hours in the same review stage before a pending warning appears."),
    ("escalate_disputed_claims", "true", "Automatically escalate appealed or disputed claims to Senior Approver."),
    ("storm_alert_rain_mm", "35.0", "Forecast daily rainfall (mm) threshold for Storm-Ready Baseline alerts."),
]


class ClosingConnection(sqlite3.Connection):
    """SQLite connection that commits/rolls back and closes automatically on with-block exit."""

    def __exit__(self, exc_type, exc_val, exc_tb):
        try:
            return super().__exit__(exc_type, exc_val, exc_tb)
        finally:
            self.close()


def _utc_now() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_connection() -> sqlite3.Connection:
    """Return a SQLite connection with Row access and foreign keys enabled."""
    conn = sqlite3.connect(DB_PATH, factory=ClosingConnection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    """Add a column via ALTER TABLE only if it does not already exist."""
    rows = conn.execute(f"PRAGMA table_info({table});").fetchall()
    existing_cols = {row["name"] for row in rows}
    if column not in existing_cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition};")


def _migrate_users_role_constraint(conn: sqlite3.Connection) -> None:
    """Safely expand users.role CHECK constraint to include senior_approver and admin."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='users';"
    ).fetchone()
    if row is None or "'senior_approver'" in (row["sql"] or ""):
        return

    existing_cols = {
        r["name"] for r in conn.execute("PRAGMA table_info(users);").fetchall()
    }
    has_is_active = "is_active" in existing_cols
    has_created_at = "created_at" in existing_cols

    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN;")
        conn.execute(
            """
            CREATE TABLE users_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('farmer', 'officer', 'insurer', 'senior_approver', 'admin')),
                village TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT
            );
            """
        )
        active_expr = "COALESCE(is_active, 1)" if has_is_active else "1"
        created_expr = "created_at" if has_created_at else "NULL"
        conn.execute(
            f"""
            INSERT INTO users_migrated (id, name, phone, password_hash, role, village, is_active, created_at)
            SELECT id, name, phone, password_hash, role, village, {active_expr}, {created_expr}
            FROM users;
            """
        )
        conn.execute("DROP TABLE users;")
        conn.execute("ALTER TABLE users_migrated RENAME TO users;")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def init_db() -> None:
    """Create missing tables and apply safe, additive ALTER TABLE migrations."""
    with get_connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('farmer', 'officer', 'insurer', 'senior_approver', 'admin')),
                village TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT
            );
            """
        )
        conn.commit()

        _migrate_users_role_constraint(conn)

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER NOT NULL,
                crop TEXT NOT NULL,
                claimed_damage TEXT NOT NULL,
                area_acres REAL,
                latitude REAL,
                longitude REAL,
                village TEXT NOT NULL,
                description TEXT,
                event_date TEXT NOT NULL,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'Submitted',
                ai_damage TEXT,
                ai_confidence REAL,
                probe_damage TEXT,
                probe_confidence REAL,
                affected_percent REAL,
                weather_status TEXT,
                weather_note TEXT,
                report_status TEXT,
                evidence_score INTEGER,
                FOREIGN KEY (farmer_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS photos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id INTEGER NOT NULL,
                file_path TEXT NOT NULL,
                label TEXT NOT NULL,
                taken_at TEXT,
                ai_label TEXT,
                ai_confidence REAL,
                photo_hash TEXT,
                quality_note TEXT,
                FOREIGN KEY (claim_id) REFERENCES claims(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS claim_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id INTEGER NOT NULL,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                note TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (claim_id) REFERENCES claims(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id INTEGER NOT NULL,
                report_hash TEXT NOT NULL,
                last_event_id INTEGER,
                issued_by TEXT NOT NULL,
                issued_at TEXT NOT NULL,
                FOREIGN KEY (claim_id) REFERENCES claims(id),
                FOREIGN KEY (last_event_id) REFERENCES claim_events(id)
            );
            """
        )

        # New additive tables for Modules A-L
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stage_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id INTEGER NOT NULL,
                from_status TEXT,
                to_status TEXT NOT NULL,
                actor TEXT NOT NULL,
                reason TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (claim_id) REFERENCES claims(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                target_type TEXT,
                target_id INTEGER,
                details TEXT,
                created_at TEXT NOT NULL
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS system_config (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                description TEXT,
                updated_by TEXT,
                updated_at TEXT
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                claim_id INTEGER,
                title TEXT NOT NULL,
                message TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (claim_id) REFERENCES claims(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS farmer_bank_profiles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER NOT NULL UNIQUE,
                account_holder TEXT NOT NULL,
                bank_name TEXT NOT NULL,
                ifsc TEXT NOT NULL,
                last_four_digits TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS payouts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id INTEGER NOT NULL,
                farmer_id INTEGER NOT NULL,
                approved_amount REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'AMOUNT ENTERED',
                account_holder TEXT,
                bank_name TEXT,
                ifsc TEXT,
                last_four_digits TEXT,
                transaction_ref TEXT,
                simulated_paid_at TEXT,
                farmer_confirmed_at TEXT,
                failure_reason TEXT,
                initiated_by TEXT,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (claim_id) REFERENCES claims(id),
                FOREIGN KEY (farmer_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS appeals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id INTEGER NOT NULL,
                farmer_id INTEGER NOT NULL,
                original_decision TEXT NOT NULL,
                original_rejection_reason TEXT,
                appeal_reason TEXT NOT NULL,
                evidence_paths TEXT,
                status TEXT NOT NULL DEFAULT 'APPEAL REQUESTED',
                reviewer TEXT,
                decision_reason TEXT,
                created_at TEXT NOT NULL,
                reviewed_at TEXT,
                FOREIGN KEY (claim_id) REFERENCES claims(id),
                FOREIGN KEY (farmer_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS baselines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                farmer_id INTEGER NOT NULL,
                crop TEXT NOT NULL,
                village TEXT NOT NULL,
                latitude REAL,
                longitude REAL,
                area_acres REAL,
                notes TEXT,
                photo_paths TEXT NOT NULL,
                forecast_rain_mm REAL,
                linked_claim_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY (farmer_id) REFERENCES users(id),
                FOREIGN KEY (linked_claim_id) REFERENCES claims(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS followups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                claim_id INTEGER NOT NULL,
                farmer_id INTEGER NOT NULL,
                file_path TEXT NOT NULL,
                notes TEXT,
                ai_label TEXT,
                ai_confidence REAL,
                affected_percent REAL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (claim_id) REFERENCES claims(id),
                FOREIGN KEY (farmer_id) REFERENCES users(id)
            );
            """
        )

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tnau_advisories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                district TEXT NOT NULL,
                crop TEXT NOT NULL,
                damage_category TEXT NOT NULL,
                growth_stage TEXT NOT NULL,
                recovery_considerations TEXT NOT NULL,
                replanting_considerations TEXT NOT NULL,
                monitoring_notes TEXT,
                source_citation TEXT NOT NULL,
                source_date TEXT NOT NULL,
                updated_by TEXT,
                updated_at TEXT NOT NULL
            );
            """
        )

        # Additive ALTER TABLE migrations only when columns are missing.
        migrations = [
            ("users", "is_active", "INTEGER NOT NULL DEFAULT 1"),
            ("users", "created_at", "TEXT"),
            ("claims", "report_status", "TEXT"),
            ("claims", "evidence_score", "INTEGER"),
            ("claims", "probe_damage", "TEXT"),
            ("claims", "probe_confidence", "REAL"),
            ("claims", "affected_percent", "REAL"),
            ("claims", "weather_status", "TEXT"),
            ("claims", "weather_note", "TEXT"),
            ("claims", "event_time", "TEXT"),
            ("claims", "deadline_hours_left", "REAL"),
            ("claims", "score_breakdown", "TEXT"),
            ("claims", "duplicate_count", "INTEGER DEFAULT 0"),
            ("claims", "final_decision_locked", "INTEGER DEFAULT 0"),
            ("claims", "updated_at", "TEXT"),
            ("claims", "current_stage_started_at", "TEXT"),
            ("claims", "request_reason", "TEXT"),
            ("claims", "assigned_officer", "TEXT"),
            ("claims", "officer_observations", "TEXT"),
            ("claims", "insurer_decision", "TEXT"),
            ("claims", "rejection_reason", "TEXT"),
            ("claims", "approved_amount", "REAL"),
            ("claims", "escalation_reason", "TEXT"),
            ("claims", "escalated_by", "TEXT"),
            ("claims", "senior_decision", "TEXT"),
            ("claims", "senior_reason", "TEXT"),
            ("claims", "ai_model_version", "TEXT"),
            ("claims", "ai_override_label", "TEXT"),
            ("claims", "ai_override_reason", "TEXT"),
            ("claims", "ai_overridden_by", "TEXT"),
            ("claims", "baseline_id", "INTEGER"),
            ("photos", "photo_hash", "TEXT"),
            ("photos", "quality_note", "TEXT"),
            ("photos", "photo_role", "TEXT DEFAULT 'damage'"),
            ("photos", "overlay_path", "TEXT"),
            ("photos", "sha256_hash", "TEXT"),
            ("photos", "phash", "TEXT"),
            ("photos", "round_number", "INTEGER DEFAULT 1"),
        ]
        for table, column, definition in migrations:
            _ensure_column(conn, table, column, definition)

        # Backfill timestamps on existing claims without touching any claim values.
        conn.execute(
            "UPDATE claims SET updated_at = created_at WHERE updated_at IS NULL;"
        )
        conn.execute(
            "UPDATE claims SET current_stage_started_at = created_at WHERE current_stage_started_at IS NULL;"
        )

        # Seed default configurable rules safely.
        now_utc = _utc_now()
        for key, value, desc in DEFAULT_CONFIG:
            conn.execute(
                """
                INSERT OR IGNORE INTO system_config (key, value, description, updated_by, updated_at)
                VALUES (?, ?, ?, 'system', ?);
                """,
                (key, value, desc, now_utc),
            )

        conn.commit()


def hash_password(password: str) -> str:
    """Hash a password with a random 16-byte salt using PBKDF2-HMAC-SHA256."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plain-text password against a stored salt$digest PBKDF2 hash."""
    if "$" not in stored_hash:
        return False
    salt_hex, expected_hex = stored_hash.split("$", 1)
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return hmac.compare_digest(candidate, expected)


def create_user(name: str, phone: str, password: str, role: str, village: str) -> tuple[bool, str]:
    """Create a user of any valid role. Used internally, by seed_users.py, and by Admin."""
    clean_name = name.strip()
    clean_phone = phone.strip()
    clean_village = village.strip()

    if role not in VALID_ROLES:
        return False, f"Invalid role '{role}'."
    if not clean_name or not clean_phone or not password or not clean_village:
        return False, "All fields are required."
    if len(password) < 6:
        return False, "Password must be at least 6 characters long."

    password_hash = hash_password(password)
    try:
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO users (name, phone, password_hash, role, village, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, 1, ?);
                """,
                (clean_name, clean_phone, password_hash, role, clean_village, _utc_now()),
            )
            conn.commit()
        return True, f"Account created for {clean_name} ({role})."
    except sqlite3.IntegrityError:
        return False, "An account with this phone number already exists."


def register_farmer(name: str, phone: str, password: str, village: str) -> tuple[bool, str]:
    """Public self-registration endpoint; strictly assigns the 'farmer' role."""
    return create_user(name=name, phone=phone, password=password, role="farmer", village=village)


def authenticate_user(phone: str, password: str) -> Optional[dict]:
    """Return active user details (without password_hash) if credentials match, else None."""
    clean_phone = phone.strip()
    if not clean_phone or not password:
        return None

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, name, phone, password_hash, role, village, COALESCE(is_active, 1) AS is_active
            FROM users
            WHERE phone = ?;
            """,
            (clean_phone,),
        ).fetchone()

    if row is None or int(row["is_active"]) != 1:
        return None
    if not verify_password(password, row["password_hash"]):
        return None

    return {
        "id": row["id"],
        "name": row["name"],
        "phone": row["phone"],
        "role": row["role"],
        "village": row["village"],
        "is_active": int(row["is_active"]),
    }


def create_claim_record(
    farmer_id: int,
    crop: str,
    claimed_damage: str,
    area_acres: float,
    latitude: float,
    longitude: float,
    village: str,
    description: str,
    event_date: str,
    created_at: str,
    report_status: str,
    deadline_hours_left: float,
    event_time: str = "",
    baseline_id: Optional[int] = None,
) -> int:
    """Insert a new claim row and return its generated claim ID."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO claims (
                farmer_id, crop, claimed_damage, area_acres, latitude, longitude,
                village, description, event_date, event_time, created_at, updated_at,
                current_stage_started_at, status, report_status, deadline_hours_left, baseline_id
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Submitted', ?, ?, ?);
            """,
            (
                farmer_id,
                crop,
                claimed_damage,
                area_acres,
                latitude,
                longitude,
                village.strip(),
                description.strip(),
                event_date,
                event_time.strip(),
                created_at,
                created_at,
                created_at,
                report_status,
                deadline_hours_left,
                baseline_id,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def add_photo_record(
    claim_id: int,
    file_path: str,
    label: str,
    taken_at: str,
    ai_label: str,
    ai_confidence: float,
    photo_hash: str,
    quality_note: str,
    photo_role: str = "damage",
    overlay_path: str = "",
    sha256_hash: str = "",
    phash: str = "",
    round_number: int = 1,
) -> int:
    """Insert a photo record linked to a claim and return its row ID."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO photos (
                claim_id, file_path, label, taken_at, ai_label, ai_confidence,
                photo_hash, quality_note, photo_role, overlay_path,
                sha256_hash, phash, round_number
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                claim_id,
                file_path,
                label,
                taken_at,
                ai_label,
                ai_confidence,
                photo_hash,
                quality_note,
                photo_role,
                overlay_path,
                sha256_hash,
                phash,
                round_number,
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def add_claim_event(claim_id: int, actor: str, action: str, note: str, created_at: str) -> int:
    """Append an immutable audit trail entry to claim_events."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO claim_events (claim_id, actor, action, note, created_at)
            VALUES (?, ?, ?, ?, ?);
            """,
            (claim_id, actor, action, note, created_at),
        )
        conn.commit()
        return int(cursor.lastrowid)


def add_stage_history(
    claim_id: int,
    from_status: Optional[str],
    to_status: str,
    actor: str,
    reason: str = "",
    created_at: Optional[str] = None,
) -> int:
    """Record a lifecycle stage transition in stage_history."""
    ts = created_at or _utc_now()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO stage_history (claim_id, from_status, to_status, actor, reason, created_at)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (claim_id, from_status, to_status, actor, reason.strip(), ts),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_stage_history(claim_id: int) -> list[dict]:
    """Return chronological stage transitions for a claim."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM stage_history WHERE claim_id = ? ORDER BY id ASC;",
            (claim_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def update_claim_analysis(
    claim_id: int,
    status: str,
    ai_damage: str,
    ai_confidence: float,
    probe_damage: str,
    probe_confidence: float,
    affected_percent: float,
    weather_status: str,
    weather_note: str,
    evidence_score: int,
    score_breakdown: str,
    duplicate_count: int,
    ai_model_version: str = "openai/clip-vit-base-patch32",
) -> None:
    """Persist computed AI, region, weather, duplicate, and score results on a claim."""
    now_utc = _utc_now()
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE claims
            SET status = ?,
                ai_damage = ?,
                ai_confidence = ?,
                probe_damage = ?,
                probe_confidence = ?,
                affected_percent = ?,
                weather_status = ?,
                weather_note = ?,
                evidence_score = ?,
                score_breakdown = ?,
                duplicate_count = ?,
                ai_model_version = ?,
                updated_at = ?,
                current_stage_started_at = ?
            WHERE id = ?;
            """,
            (
                status,
                ai_damage,
                ai_confidence,
                probe_damage,
                probe_confidence,
                affected_percent,
                weather_status,
                weather_note,
                evidence_score,
                score_breakdown,
                duplicate_count,
                ai_model_version,
                now_utc,
                now_utc,
                claim_id,
            ),
        )
        conn.commit()


def get_claim_by_id(claim_id: int) -> Optional[dict]:
    """Fetch a single claim joined with its farmer's name and phone."""
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT c.*, u.name AS farmer_name, u.phone AS farmer_phone
            FROM claims c
            JOIN users u ON u.id = c.farmer_id
            WHERE c.id = ?;
            """,
            (claim_id,),
        ).fetchone()
    return dict(row) if row else None


def get_farmer_claims(farmer_id: int) -> list[dict]:
    """Return all claims belonging to a specific farmer, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM claims
            WHERE farmer_id = ?
            ORDER BY id DESC;
            """,
            (farmer_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_claim_photos(claim_id: int, photo_role: Optional[str] = None) -> list[dict]:
    """Return photos for a claim, optionally filtered by photo_role."""
    with get_connection() as conn:
        if photo_role:
            rows = conn.execute(
                """
                SELECT * FROM photos
                WHERE claim_id = ? AND photo_role = ?
                ORDER BY id ASC;
                """,
                (claim_id, photo_role),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT * FROM photos
                WHERE claim_id = ?
                ORDER BY id ASC;
                """,
                (claim_id,),
            ).fetchall()
    return [dict(r) for r in rows]


def get_claim_events(claim_id: int) -> list[dict]:
    """Return chronological audit trail events for a claim."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM claim_events
            WHERE claim_id = ?
            ORDER BY id ASC;
            """,
            (claim_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_notification(user_id: int, title: str, message: str, claim_id: Optional[int] = None) -> int:
    """Create an in-app notification for a user."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO notifications (user_id, claim_id, title, message, is_read, created_at)
            VALUES (?, ?, ?, ?, 0, ?);
            """,
            (user_id, claim_id, title.strip(), message.strip(), _utc_now()),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_user_notifications(user_id: int, unread_only: bool = False) -> list[dict]:
    """Return notifications for a user, newest first."""
    query = "SELECT * FROM notifications WHERE user_id = ?"
    if unread_only:
        query += " AND is_read = 0"
    query += " ORDER BY id DESC;"
    with get_connection() as conn:
        rows = conn.execute(query, (user_id,)).fetchall()
    return [dict(r) for r in rows]


def mark_notifications_read(user_id: int) -> None:
    """Mark all notifications for a user as read."""
    with get_connection() as conn:
        conn.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?;", (user_id,))
        conn.commit()


def add_audit_log(
    actor: str,
    actor_role: str,
    action: str,
    target_type: str = "",
    target_id: Optional[int] = None,
    details: str = "",
) -> int:
    """Write a system-wide audit log entry."""
    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO audit_log (actor, actor_role, action, target_type, target_id, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?);
            """,
            (actor, actor_role, action, target_type, target_id, details, _utc_now()),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_audit_logs(limit: int = 200) -> list[dict]:
    """Return recent system audit log entries."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY id DESC LIMIT ?;",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_config_value(key: str, default: str = "") -> str:
    """Fetch a configurable rule value from system_config."""
    with get_connection() as conn:
        row = conn.execute("SELECT value FROM system_config WHERE key = ?;", (key,)).fetchone()
    return str(row["value"]) if row else default


def set_config_value(key: str, value: str, updated_by: str, description: Optional[str] = None) -> None:
    """Update or insert a configurable system setting and log the change."""
    now_utc = _utc_now()
    with get_connection() as conn:
        if description is not None:
            conn.execute(
                """
                INSERT INTO system_config (key, value, description, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    description = excluded.description,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at;
                """,
                (key, str(value), description, updated_by, now_utc),
            )
        else:
            conn.execute(
                """
                INSERT INTO system_config (key, value, updated_by, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_by = excluded.updated_by,
                    updated_at = excluded.updated_at;
                """,
                (key, str(value), updated_by, now_utc),
            )
        conn.commit()
    add_audit_log(updated_by, "admin", "CONFIG_UPDATED", "system_config", None, f"{key}={value}")


def get_all_config() -> list[dict]:
    """Return all configurable system_config rows."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM system_config ORDER BY key ASC;").fetchall()
    return [dict(r) for r in rows]


def get_all_users() -> list[dict]:
    """Return all user accounts (without password hashes) for System Administrator."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, name, phone, role, village, COALESCE(is_active, 1) AS is_active, created_at
            FROM users
            ORDER BY id ASC;
            """
        ).fetchall()
    return [dict(r) for r in rows]


def set_user_active(user_id: int, is_active: bool, admin_name: str) -> tuple[bool, str]:
    """Activate or deactivate a user account."""
    val = 1 if is_active else 0
    with get_connection() as conn:
        cur = conn.execute("UPDATE users SET is_active = ? WHERE id = ?;", (val, user_id))
        conn.commit()
        if cur.rowcount == 0:
            return False, "User not found."
    action = "USER_ACTIVATED" if is_active else "USER_DEACTIVATED"
    add_audit_log(admin_name, "admin", action, "users", user_id, f"is_active={val}")
    return True, f"User #{user_id} active status set to {bool(val)}."


def update_user_role(user_id: int, new_role: str, admin_name: str) -> tuple[bool, str]:
    """Assign a valid role to an existing user account."""
    if new_role not in VALID_ROLES:
        return False, f"Invalid role '{new_role}'."
    with get_connection() as conn:
        cur = conn.execute("UPDATE users SET role = ? WHERE id = ?;", (new_role, user_id))
        conn.commit()
        if cur.rowcount == 0:
            return False, "User not found."
    add_audit_log(admin_name, "admin", "ROLE_UPDATED", "users", user_id, f"role={new_role}")
    return True, f"User #{user_id} role updated to '{new_role}'."
