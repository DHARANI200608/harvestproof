from database import get_conn


def init_events():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS claim_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            claim_id INTEGER NOT NULL,
            actor TEXT,
            action TEXT,
            note TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (claim_id) REFERENCES claims(id)
        )
    """)
    conn.commit()
    conn.close()


def get_all_claims():
    conn = get_conn()
    c = conn.cursor()
    c.execute("""
        SELECT claims.*, users.name AS farmer_name
        FROM claims
        JOIN users ON users.id = claims.farmer_id
        ORDER BY claims.id DESC
    """)
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def get_photos(claim_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM photos WHERE claim_id = ? ORDER BY id", (claim_id,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def get_events(claim_id):
    conn = get_conn()
    c = conn.cursor()
    c.execute("SELECT * FROM claim_events WHERE claim_id = ? ORDER BY id", (claim_id,))
    rows = [dict(r) for r in c.fetchall()]
    conn.close()
    return rows


def add_event(claim_id, actor, action, note):
    conn = get_conn()
    c = conn.cursor()
    c.execute(
        "INSERT INTO claim_events (claim_id, actor, action, note) VALUES (?, ?, ?, ?)",
        (claim_id, actor, action, note),
    )
    conn.commit()
    conn.close()


def update_status(claim_id, status):
    conn = get_conn()
    c = conn.cursor()
    c.execute("UPDATE claims SET status = ? WHERE id = ?", (status, claim_id))
    conn.commit()
    conn.close()