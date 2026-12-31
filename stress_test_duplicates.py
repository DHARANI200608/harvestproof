"""Honest stress test for HarvestProof duplicate detection (Step 8).

Uses manipulations NOT used for tuning, evaluated with FROZEN thresholds from duplicates.py
(no retuning!). Saves results to eval_data/stress_results.json.

Stress manipulations (6 types, applied to real photos in eval_data/genuine/):
1. low_jpeg               - JPEG re-compression at quality=15
2. rotate_90              - 90-degree clockwise rotation
3. heavy_color            - Heavy color saturation (2.1x) + contrast (1.9x) shift
4. text_overlay           - Bold dark banner + white text watermark across the image
5. combo_crop_flip_bright - 15% crop + horizontal flip + brightness 1.35x
6. screen_photo_border    - Slight 4-degree tilt + resize inside thick dark frame
"""

import io
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

from ai_model import extract_image_embedding
from duplicates import (
    CLIP_COSINE_THRESHOLD,
    CV2_AVAILABLE,
    DUPLICATE_HAMMING_THRESHOLD,
    MIRROR_DHASH_THRESHOLD,
    ORB_INLIER_THRESHOLD,
    compute_clip_cosine,
    compute_dhash,
    compute_orb_ransac_score,
    evaluate_pair_signals,
    extract_orb_features,
    hamming_distance,
)

ROOT = Path(__file__).resolve().parent
GENUINE_DIR = ROOT / "eval_data" / "genuine"
OUT_JSON = ROOT / "eval_data" / "stress_results.json"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

STRESS_MODES = (
    "low_jpeg",
    "rotate_90",
    "heavy_color",
    "text_overlay",
    "combo_crop_flip_bright",
    "screen_photo_border",
)


def _apply_stress_transform(img: Image.Image, mode: str) -> Image.Image:
    rgb = img.convert("RGB")
    w, h = rgb.size
    if mode == "low_jpeg":
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=15)
        buf.seek(0)
        return Image.open(buf).convert("RGB")
    if mode == "rotate_90":
        return rgb.transpose(Image.Transpose.ROTATE_270)
    if mode == "heavy_color":
        out = ImageEnhance.Color(rgb).enhance(2.1)
        return ImageEnhance.Contrast(out).enhance(1.9)
    if mode == "text_overlay":
        out = rgb.copy()
        draw = ImageDraw.Draw(out)
        band_h = max(36, int(h * 0.14))
        y0 = (h - band_h) // 2
        draw.rectangle([0, y0, w, y0 + band_h], fill=(20, 20, 20))
        draw.text((int(w * 0.08), y0 + band_h // 3), "FORWARDED WHATSAPP COPY 2026", fill=(255, 255, 255))
        return out
    if mode == "combo_crop_flip_bright":
        mx, my = int(w * 0.15), int(h * 0.15)
        cropped = rgb.crop((mx, my, max(mx + 10, w - mx), max(my + 10, h - my))).resize((w, h), Image.Resampling.LANCZOS)
        flipped = cropped.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        return ImageEnhance.Brightness(flipped).enhance(1.35)
    if mode == "screen_photo_border":
        tilted = rgb.rotate(4, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(18, 20, 24))
        inner = tilted.resize((max(80, int(w * 0.78)), max(60, int(h * 0.76))), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (w, h), (15, 16, 20))
        canvas.paste(inner, ((w - inner.width) // 2, (h - inner.height) // 2))
        return canvas
    return rgb


def _extract_feat(label: str, rgb: Image.Image, use_clip: bool) -> dict:
    flipped = rgb.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    emb = extract_image_embedding(rgb) if use_clip else None
    return {
        "label": label,
        "dhash": compute_dhash(rgb),
        "mirror_dhash": compute_dhash(flipped),
        "orb": extract_orb_features(rgb),
        "orb_mirror": extract_orb_features(flipped),
        "clip_emb": emb,
    }


def _check_against_refs(q: dict, refs: list[dict]) -> dict:
    best_d, best_m, best_og, best_oi, best_of, best_c = 64, 64, 0, 0, False, None
    for ref in refs:
        d = hamming_distance(q["dhash"], ref["dhash"])
        if d < best_d:
            best_d = d
        m = min(hamming_distance(q["mirror_dhash"], ref["dhash"]), hamming_distance(q["dhash"], ref["mirror_dhash"]))
        if m < best_m:
            best_m = m
        if CV2_AVAILABLE:
            ores = compute_orb_ransac_score(q["orb"], q["orb_mirror"], ref["orb"])
            if ores["inliers"] > best_oi:
                best_oi, best_og, best_of = ores["inliers"], ores["good_matches"], ores["flipped"]
        cos = compute_clip_cosine(q["clip_emb"], ref["clip_emb"])
        if cos is not None and (best_c is None or cos > best_c):
            best_c = cos

    return evaluate_pair_signals(
        dhash_dist=best_d,
        mirror_dist=best_m,
        orb_good=best_og,
        orb_inliers=best_oi,
        orb_flipped=best_of,
        clip_cosine=best_c,
        dhash_threshold=DUPLICATE_HAMMING_THRESHOLD,
        mirror_threshold=MIRROR_DHASH_THRESHOLD,
        orb_inlier_threshold=ORB_INLIER_THRESHOLD if CV2_AVAILABLE else None,
        clip_threshold=CLIP_COSINE_THRESHOLD,
    )


def run_stress_test(use_clip: bool = True) -> dict:
    genuine_paths = sorted(p for p in GENUINE_DIR.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS)[:25]
    genuine_feats = []
    for i, p in enumerate(genuine_paths, start=1):
        with Image.open(p) as im:
            genuine_feats.append(_extract_feat(f"G-{i:02d}:{p.name}", im.convert("RGB"), use_clip=use_clip))

    clip_ok = sum(1 for f in genuine_feats if f["clip_emb"] is not None)

    # False-positive rate on genuine photos (compared strictly against earlier genuine photos)
    genuine_fp = 0
    for idx, g in enumerate(genuine_feats):
        ev = _check_against_refs(g, genuine_feats[:idx])
        if ev["is_duplicate"]:
            genuine_fp += 1

    # Use first 12 genuine photos across all 6 stress modes -> 72 stress claims? Keep small: 3 per mode = 18 stress claims
    sample_per_mode = 3
    per_type: dict[str, dict] = {}
    sample_rows: list[dict] = []
    total_caught = 0
    total_stress = 0

    for m_idx, mode in enumerate(STRESS_MODES):
        caught = 0
        for j in range(sample_per_mode):
            src_idx = (m_idx * sample_per_mode + j) % len(genuine_paths)
            src_path = genuine_paths[src_idx]
            with Image.open(src_path) as im:
                s_img = _apply_stress_transform(im, mode)
            s_feat = _extract_feat(f"S-{mode}-{j + 1}", s_img, use_clip=use_clip)
            ev = _check_against_refs(s_feat, genuine_feats)
            if ev["is_duplicate"]:
                caught += 1
            sample_rows.append(
                {
                    "mode": mode,
                    "source_file": src_path.name,
                    "detected": bool(ev["is_duplicate"]),
                    "checks_fired": "; ".join(ev["checks_fired"]),
                    "dhash_dist": ev["dhash_dist"],
                    "mirror_dist": ev["mirror_dist"],
                    "orb_inliers": ev["orb_inliers"],
                    "clip_cosine": ev["clip_cosine"],
                }
            )
        per_type[mode] = {
            "caught": caught,
            "total": sample_per_mode,
            "recall": round(caught / sample_per_mode, 4),
        }
        total_caught += caught
        total_stress += sample_per_mode

    result = {
        "label": "Stress test (not used for tuning), our own small set",
        "frozen_thresholds": {
            "dhash_threshold": DUPLICATE_HAMMING_THRESHOLD,
            "mirror_threshold": MIRROR_DHASH_THRESHOLD,
            "orb_inlier_threshold": ORB_INLIER_THRESHOLD,
            "clip_threshold": CLIP_COSINE_THRESHOLD,
        },
        "genuine_total": len(genuine_feats),
        "genuine_false_positives": genuine_fp,
        "genuine_fpr": round(genuine_fp / len(genuine_feats), 4) if genuine_feats else 0.0,
        "stress_total": total_stress,
        "stress_caught": total_caught,
        "stress_recall_overall": round(total_caught / total_stress, 4) if total_stress else 0.0,
        "clip_ok_genuine": clip_ok,
        "cv2_available": CV2_AVAILABLE,
        "per_type": per_type,
        "rows": sample_rows,
    }
    OUT_JSON.write_text(json.dumps(result, indent=2), encoding="utf-8")

    print("=== HarvestProof Stress Test (NOT used for tuning, our own small set) ===")
    print(f"Frozen thresholds: {result['frozen_thresholds']}")
    print(f"CLIP OK (genuine): {clip_ok}/{len(genuine_feats)} | CV2: {CV2_AVAILABLE}")
    print(f"Genuine false positives: {genuine_fp}/{len(genuine_feats)} ({result['genuine_fpr']:.1%})")
    print(f"Overall stress recall  : {total_caught}/{total_stress} ({result['stress_recall_overall']:.1%})")
    for mode, st in per_type.items():
        print(f"  {mode:<24}: {st['caught']}/{st['total']} ({st['recall']:.1%})")
    print(f"Saved to {OUT_JSON}")
    return result


if __name__ == "__main__":
    run_stress_test(use_clip=True)
