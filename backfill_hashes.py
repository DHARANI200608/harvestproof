import os

from PIL import Image

from database import get_conn, init_db, save_photo_hash
from duplicates import dhash

init_db()

conn = get_conn()
rows = conn.execute(
    "SELECT id, file_path FROM photos WHERE photo_hash IS NULL"
).fetchall()
conn.close()

done = 0
missing = 0
for row in rows:
    path = row["file_path"]
    if not os.path.exists(path):
        missing += 1
        continue
    save_photo_hash(row["id"], dhash(Image.open(path)))
    done += 1

print(f"Fingerprinted {done} photos, {missing} files missing.")