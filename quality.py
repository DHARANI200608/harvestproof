"""Pre-save Evidence Coach image quality and slot-duplication checks."""

import hashlib
from typing import Optional

import numpy as np
from PIL import Image

from i18n import t

REQUIRED_SLOTS = ("NE Corner", "NW Corner", "SE Corner", "SW Corner", "Close-up")
DARK_BRIGHTNESS_THRESHOLD = 45.0
BRIGHT_BRIGHTNESS_THRESHOLD = 215.0
MIN_WIDTH = 400
MIN_HEIGHT = 300
BLUR_EDGE_VARIANCE_THRESHOLD = 35.0


def _compute_edge_variance(gray_array: np.ndarray) -> float:
    """Measure sharpness via variance of horizontal and vertical intensity gradients."""
    arr = gray_array.astype(np.float32)
    dx = np.diff(arr, axis=1)
    dy = np.diff(arr, axis=0)
    return float((np.var(dx) + np.var(dy)) * 0.5)


def analyze_photo_quality(image: Image.Image, slot_label: str, lang: str = "en") -> dict:
    """Check brightness, resolution, and sharpness for one field photo."""
    width, height = image.size
    gray = np.asarray(image.convert("L"), dtype=np.float32)
    mean_brightness = float(np.mean(gray))
    edge_variance = _compute_edge_variance(gray)

    warnings: list[str] = []
    tags: list[str] = []

    if width < MIN_WIDTH or height < MIN_HEIGHT:
        warnings.append(t("coach_too_small", lang, slot=slot_label, w=width, h=height))
        tags.append("too_small")

    if mean_brightness < DARK_BRIGHTNESS_THRESHOLD:
        warnings.append(t("coach_too_dark", lang, slot=slot_label, val=mean_brightness))
        tags.append("too_dark")
    elif mean_brightness > BRIGHT_BRIGHTNESS_THRESHOLD:
        warnings.append(t("coach_too_bright", lang, slot=slot_label, val=mean_brightness))
        tags.append("too_bright")

    if edge_variance < BLUR_EDGE_VARIANCE_THRESHOLD:
        warnings.append(t("coach_blurry", lang, slot=slot_label, val=edge_variance))
        tags.append("blurry")

    note = "OK" if not tags else ", ".join(tags)
    return {
        "slot": slot_label,
        "width": width,
        "height": height,
        "brightness": round(mean_brightness, 1),
        "edge_variance": round(edge_variance, 1),
        "warnings": warnings,
        "tags": tags,
        "quality_note": note,
    }


def _dhash_bits(image: Image.Image, hash_size: int = 8) -> str:
    """Compute a compact 64-bit difference hash hex string for slot comparison."""
    resized = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = np.asarray(resized, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = "".join("1" if bit else "0" for bit in diff.flatten())
    return f"{int(bits, 2):016x}"


def _hamming_hex(hex_a: str, hex_b: str) -> int:
    """Return Hamming distance between two equal-length hex hash strings."""
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def check_submission_photos(
    slot_images: dict[str, tuple[Image.Image, Optional[bytes]]],
    lang: str = "en",
) -> dict:
    """Run all Evidence Coach checks across the 5 guided slots before saving."""
    warnings: list[str] = []
    per_slot_notes: dict[str, str] = {}
    byte_hashes: dict[str, str] = {}
    dhashes: dict[str, str] = {}
    duplicate_pairs: list[tuple[str, str]] = []

    if "Close-up" not in slot_images or slot_images["Close-up"] is None:
        warnings.append(t("coach_missing_closeup", lang))

    present_slots = [slot for slot in REQUIRED_SLOTS if slot in slot_images and slot_images[slot] is not None]

    for slot in present_slots:
        image, raw_bytes = slot_images[slot]
        result = analyze_photo_quality(image=image, slot_label=slot, lang=lang)
        warnings.extend(result["warnings"])
        per_slot_notes[slot] = result["quality_note"]

        if raw_bytes is not None:
            byte_hashes[slot] = hashlib.sha256(raw_bytes).hexdigest()
        dhashes[slot] = _dhash_bits(image)

    # Catch exact byte matches or visually identical photos placed in two slots.
    for idx, slot_a in enumerate(present_slots):
        for slot_b in present_slots[idx + 1 :]:
            same_bytes = (
                slot_a in byte_hashes
                and slot_b in byte_hashes
                and byte_hashes[slot_a] == byte_hashes[slot_b]
            )
            near_dhash = _hamming_hex(dhashes[slot_a], dhashes[slot_b]) <= 5
            if same_bytes or near_dhash:
                duplicate_pairs.append((slot_a, slot_b))
                warnings.append(t("coach_duplicate_slot", lang, slot_a=slot_a, slot_b=slot_b))
                for dup_slot in (slot_a, slot_b):
                    if per_slot_notes[dup_slot] == "OK":
                        per_slot_notes[dup_slot] = "duplicate_slot"
                    elif "duplicate_slot" not in per_slot_notes[dup_slot]:
                        per_slot_notes[dup_slot] += ", duplicate_slot"

    return {
        "has_all_five": len(present_slots) == len(REQUIRED_SLOTS),
        "warnings": warnings,
        "per_slot_notes": per_slot_notes,
        "duplicate_pairs": duplicate_pairs,
    }
