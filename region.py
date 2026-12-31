"""HSV color region analysis (affected-area indicator) with top-down sky removal."""

import numpy as np
from PIL import Image

# Cut-offs chosen from the project's paddy evaluation data (kept as named constants).
HEALTHY_MAX_PERCENT = 45.0
MIXED_MAX_PERCENT = 70.0

REGION_DISCLAIMER = (
    "Affected-area indicator only (NOT damage severity, acreage, or yield). "
    "Known limits: ripe golden paddy, heavy shadows, and muddy water can look like damage."
)


def classify_affected_band(affected_percent: float) -> str:
    """Map affected-area percentage to Mostly healthy / Mixed / Mostly affected."""
    if affected_percent < HEALTHY_MAX_PERCENT:
        return "Mostly healthy"
    if affected_percent < MIXED_MAX_PERCENT:
        return "Mixed"
    return "Mostly affected"


def _compute_sky_mask(hsv_arr: np.ndarray) -> np.ndarray:
    """Detect sky as a continuous per-column run starting from the top edge (y=0)."""
    height, width, _ = hsv_arr.shape
    h = hsv_arr[:, :, 0]
    s = hsv_arr[:, :, 1]
    v = hsv_arr[:, :, 2]

    # Sky pixels: pale/bright low-saturation clouds or blue sky hues (Pillow H in 0..255).
    is_sky_candidate = ((s <= 70) & (v >= 160)) | ((h >= 120) & (h <= 185) & (v >= 105))

    sky_mask = np.zeros((height, width), dtype=bool)
    for col in range(width):
        col_candidates = is_sky_candidate[:, col]
        if not col_candidates[0]:
            continue
        non_sky_indices = np.flatnonzero(~col_candidates)
        if len(non_sky_indices) == 0:
            sky_mask[:, col] = True
        else:
            sky_mask[: non_sky_indices[0], col] = True
    return sky_mask


def analyze_region(image: Image.Image, max_side: int = 480) -> dict:
    """Remove top sky, compare healthy green vs non-green pixels, and render red/green overlay."""
    rgb_img = image.convert("RGB")
    if max(rgb_img.size) > max_side:
        rgb_img = rgb_img.copy()
        rgb_img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)

    hsv_arr = np.asarray(rgb_img.convert("HSV"), dtype=np.uint8)
    rgb_arr = np.asarray(rgb_img, dtype=np.float32)

    sky_mask = _compute_sky_mask(hsv_arr)
    crop_mask = ~sky_mask

    h = hsv_arr[:, :, 0]
    s = hsv_arr[:, :, 1]
    v = hsv_arr[:, :, 2]

    # Healthy green vegetation in Pillow HSV (0..255 scale): hue ~54..162 deg, moderate S and V.
    green_mask = crop_mask & (h >= 38) & (h <= 115) & (s >= 42) & (v >= 35)
    affected_mask = crop_mask & (~green_mask)

    crop_pixel_count = int(np.sum(crop_mask))
    if crop_pixel_count == 0:
        affected_percent = 0.0
    else:
        affected_percent = round(float(np.sum(affected_mask)) / crop_pixel_count * 100.0, 1)

    band = classify_affected_band(affected_percent)

    # Blend green on healthy pixels, red on affected pixels, and dim removed sky pixels.
    overlay = rgb_arr.copy()
    overlay[green_mask] = overlay[green_mask] * 0.55 + np.array([34.0, 160.0, 74.0]) * 0.45
    overlay[affected_mask] = overlay[affected_mask] * 0.55 + np.array([215.0, 50.0, 45.0]) * 0.45
    overlay[sky_mask] = overlay[sky_mask] * 0.35 + np.array([140.0, 150.0, 160.0]) * 0.65

    overlay_image = Image.fromarray(np.clip(overlay, 0, 255).astype(np.uint8))

    return {
        "affected_percent": affected_percent,
        "healthy_percent": round(100.0 - affected_percent, 1),
        "band": band,
        "sky_removed_percent": round(float(np.mean(sky_mask)) * 100.0, 1),
        "overlay_image": overlay_image,
        "disclaimer": REGION_DISCLAIMER,
    }
