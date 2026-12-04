import os
import hashlib
from PIL import Image

RAW_DIR = os.path.join("dataset", "raw")
MIN_SIZE = 128  # pixels

for label in sorted(os.listdir(RAW_DIR)):
    folder = os.path.join(RAW_DIR, label)
    if not os.path.isdir(folder):
        continue

    seen = set()
    removed = 0

    for name in os.listdir(folder):
        path = os.path.join(folder, name)

        # remove corrupt or too-small images
        try:
            with Image.open(path) as img:
                img.verify()
            with Image.open(path) as img:
                w, h = img.size
            if w < MIN_SIZE or h < MIN_SIZE:
                raise ValueError("too small")
        except Exception:
            os.remove(path)
            removed += 1
            continue

        # remove exact duplicate files
        with open(path, "rb") as f:
            digest = hashlib.md5(f.read()).hexdigest()
        if digest in seen:
            os.remove(path)
            removed += 1
        else:
            seen.add(digest)

    left = len(os.listdir(folder))
    print(f"{label}: {left} images left, {removed} removed")
