from database import get_conn
from evidence import issue_report, verify_report

CLAIM = 4

report = issue_report(CLAIM, "Test run")
fingerprint = report["report_hash"]
print("Fingerprint:", fingerprint)
print("Check 1, untouched claim:", verify_report(CLAIM, fingerprint)["status"])
print("Check 2, made-up fingerprint:", verify_report(CLAIM, "abc123")["status"])

# change one field on purpose, check, and always put it back
conn = get_conn()
original = conn.execute("SELECT village FROM claims WHERE id = ?", (CLAIM,)).fetchone()["village"]
try:
    conn.execute("UPDATE claims SET village = ? WHERE id = ?", ("Tampered", CLAIM))
    conn.commit()
    print("Check 3, village edited:", verify_report(CLAIM, fingerprint)["status"])
finally:
    conn.execute("UPDATE claims SET village = ? WHERE id = ?", (original, CLAIM))
    conn.commit()
    conn.close()

print("Check 4, village restored:", verify_report(CLAIM, fingerprint)["status"])