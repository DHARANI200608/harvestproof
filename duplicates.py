import numpy as np
from PIL import Image

from claims_db import get_photos
from database import get_hashed_photos

# two photos with this many different bits or fewer count as the same photo
MAX_DISTANCE = 5


def dhash(image, size=8):
    """Short fingerprint of a photo. Similar photos get similar fingerprints."""
    img = image.convert("L").resize((size + 1, size), Image.LANCZOS)
    pixels = np.asarray(img).astype(np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    value = 0
    for bit in diff.flatten():
        value = (value << 1) | int(bit)
    return format(value, "016x")


def hamming(hash_a, hash_b):
    """Number of different bits between two fingerprints (0 means identical)."""
    return bin(int(hash_a, 16) ^ int(hash_b, 16)).count("1")


def is_duplicate(hash_a, hash_b):
    return hamming(hash_a, hash_b) <= MAX_DISTANCE


def find_claim_duplicates(claim_id):
    """For one claim, lists its photos that match a photo from any other claim."""
    own = [p for p in get_photos(claim_id) if p.get("photo_hash")]
    others = get_hashed_photos(claim_id)

    found = []
    for photo in own:
        for other in others:
            distance = hamming(photo["photo_hash"], other["photo_hash"])
            if distance <= MAX_DISTANCE:
                found.append({
                    "photo": photo["label"],
                    "other_claim": other["claim_id"],
                    "other_photo": other["label"],
                    "other_farmer": other["farmer_name"],
                    "distance": distance,
                })
                break
    return found