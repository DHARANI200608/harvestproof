"""Seed initial role accounts into HarvestProof without duplicating existing users."""

import os

from database import create_user, get_connection, init_db

DEFAULT_USERS = [
    ("Dharani", "9000000001", os.getenv("HARVESTPROOF_FARMER_PASSWORD", "farmer123"), "farmer", "Karur"),
    ("Agriculture Officer", "9000000002", os.getenv("HARVESTPROOF_OFFICER_PASSWORD", "officer123"), "officer", "Thanjavur"),
    ("Insurance Officer", "9000000003", os.getenv("HARVESTPROOF_INSURER_PASSWORD", "insurer123"), "insurer", "Chennai"),
    ("Senior Approver", "9000000004", os.getenv("HARVESTPROOF_SENIOR_PASSWORD", "senior123"), "senior_approver", "Chennai"),
    ("System Admin", "9000000005", os.getenv("HARVESTPROOF_ADMIN_PASSWORD", "admin123"), "admin", "Chennai"),
]


def seed_default_users() -> None:
    """Ensure the database exists and insert default role accounts if absent."""
    init_db()
    with get_connection() as conn:
        existing_phones = {
            row["phone"] for row in conn.execute("SELECT phone FROM users;").fetchall()
        }

    for name, phone, password, role, village in DEFAULT_USERS:
        if phone in existing_phones:
            print(f"[SKIP] {role} already exists (phone={phone})")
            continue
        ok, message = create_user(name=name, phone=phone, password=password, role=role, village=village)
        status = "OK" if ok else "ERR"
        print(f"[{status}] {message}")

    print("\nSeed check complete. Existing accounts preserved; passwords are not logged.")


if __name__ == "__main__":
    seed_default_users()
