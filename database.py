import os
import sqlite3
import hashlib

# always use the database file inside the project folder
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "harvestproof.db")


def get_conn():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()

    # users table - farmer, officer, insurer all live here
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            village TEXT
        )
    """)

    # claims table
    c.execute("""
        CREATE TABLE IF NOT EXISTS claims (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            farmer_id INTEGER NOT NULL,
            crop TEXT,
            claimed_damage TEXT,
            area_acres REAL,
            latitude REAL,
            longitude REAL,
            village TEXT,
            description TEXT,
            ai_damage TEXT,
            ai_confidence REAL,
            severity REAL,
            event_date TEXT,
            weather_status TEXT,
            weather_note TEXT,
            status TEXT DEFAULT 'Submitted',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (farmer_id) REFERENCES users(id)
        )
    """)

    # photos table - each claim has 5 photos, each with its own AI result and fingerprint
    c.execute("""
        CREATE TABLE IF NOT EXISTS photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_id INTEGER NOT NULL,
            file_path TEXT NOT NULL,
            label TEXT,
            taken_at TEXT,
            ai_label TEXT,
            ai_confidence REAL,
            photo_hash TEXT,
            FOREIGN KEY (claim_id) REFERENCES claims(id)
        )
    """)

    # older databases miss some columns, add them
    c.execute("PRAGMA table_info(claims)")
    claim_cols = [row["name"] for row in c.fetchall()]
    if "ai_confidence" not in claim_cols:
        c.execute("ALTER TABLE claims ADD COLUMN ai_confidence REAL")
    if "event_date" not in claim_cols:
        c.execute("ALTER TABLE claims ADD COLUMN event_date TEXT")
    if "weather_status" not in claim_cols:
        c.execute("ALTER TABLE claims ADD COLUMN weather_status TEXT")
    if "weather_note" not in claim_cols:
        c.execute("ALTER TABLE claims ADD COLUMN weather_note TEXT")
    if "report_status" not in claim_cols:
        c.execute("ALTER TABLE claims ADD COLUMN report_status TEXT")

    c.execute("PRAGMA table_info(photos)")
    photo_cols = [row["name"] for row in c.fetchall()]
    if "ai_label" not in photo_cols:
        c.execute("ALTER TABLE photos ADD COLUMN ai_label TEXT")
    if "ai_confidence" not in photo_cols:
        c.execute("ALTER TABLE photos ADD COLUMN ai_confidence REAL")
    if "photo_hash" not in photo_cols:
        c.execute("ALTER TABLE photos ADD COLUMN photo_hash TEXT")

    conn.commit()
    conn.close()


def hash_password(password):
    return hashlib.sha256(password.strip().encode()).hexdigest()


def register_user(name, phone, password, role, village):
    conn = get_conn()
    c = conn.cursor()
    try:
        c.execute(
            "INSERT INTO users (name, phone, password, role, village) VALUES (?, ?, ?, ?, ?)",
            (name.strip(), phone.strip(), hash_password(password), role, village.strip()),
        )
        conn.commit()
        return True
    except sqlite3.IntegrityError:
        # phone number already registered
        return False
    finally:
        conn.close()


def login_user(phone, password):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT * FROM users WHERE phone = ? AND password = ?",
        (phone.strip(), hash_password(password)),
    )
    row = c.fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def create_claim(farmer_id, crop, claimed_damage, area_acres, latitude, longitude, village, description, event_date=None):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """INSERT INTO claims
           (farmer_id, crop, claimed_damage, area_acres, latitude, longitude, village, description, event_date)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (farmer_id, crop, claimed_damage, area_acres, latitude, longitude, village, description, event_date),
    )
    claim_id = c.lastrowid
    conn.commit()
    conn.close()
    return claim_id


def add_photo(claim_id, file_path, label, taken_at, ai_label=None, ai_confidence=None, photo_hash=None):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """INSERT INTO photos (claim_id, file_path, label, taken_at, ai_label, ai_confidence, photo_hash)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (claim_id, file_path, label, taken_at, ai_label, ai_confidence, photo_hash),
    )
    conn.commit()
    conn.close()


def save_ai_result(claim_id, ai_damage, ai_confidence, severity):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """UPDATE claims
           SET ai_damage = ?, ai_confidence = ?, severity = ?, status = 'AI Checked'
           WHERE id = ?""",
        (ai_damage, ai_confidence, severity, claim_id),
    )
    conn.commit()
    conn.close()


def save_weather_result(claim_id, weather_status, weather_note):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "UPDATE claims SET weather_status = ?, weather_note = ? WHERE id = ?",
        (weather_status, weather_note, claim_id),
    )
    conn.commit()
    conn.close()


def get_farmer_claims(farmer_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "SELECT * FROM claims WHERE farmer_id = ? ORDER BY id DESC",
        (farmer_id,),
    )
    rows = c.fetchall()
    conn.close()
    return rows


def save_photo_hash(photo_id, photo_hash):
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE photos SET photo_hash = ? WHERE id = ?", (photo_hash, photo_id))
    conn.commit()
    conn.close()


def get_hashed_photos(exclude_claim_id):
    """All photos that already have a fingerprint, from claims other than the given one."""
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        """SELECT photos.id, photos.claim_id, photos.label, photos.photo_hash,
                  claims.farmer_id, users.name AS farmer_name
           FROM photos
           JOIN claims ON claims.id = photos.claim_id
           JOIN users ON users.id = claims.farmer_id
           WHERE photos.photo_hash IS NOT NULL AND photos.claim_id != ?""",
        (exclude_claim_id,),
    )
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def save_report_status(claim_id, status):
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE claims SET report_status = ? WHERE id = ?", (status, claim_id))
    conn.commit()
    conn.close()
