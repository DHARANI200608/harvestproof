"""50-Claim Evaluation with Stratified Tuning / Held-Out Test Split (Our Own Test Set).

Evaluates reused/manipulated photo detection (strictly against EARLIER claims only):
- Baseline (Before): existing dhash Hamming distance <= 5.
- Upgraded (After):  dhash + mirror-aware dhash + ORB+RANSAC (ratio test) + CLIP cosine similarity.

Threshold selection uses the TUNING SPLIT ONLY (fixed seed=42, stratified by manipulation type).
Final reported before/after metrics are computed on the HELD-OUT TEST SPLIT ONLY.
"""

import json
import random
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageEnhance

from ai_model import extract_image_embedding
from duplicates import (
    CV2_AVAILABLE,
    DUPLICATE_HAMMING_THRESHOLD,
    compute_clip_cosine,
    compute_dhash,
    compute_orb_ransac_score,
    evaluate_pair_signals,
    extract_orb_features,
    hamming_distance,
)

ROOT = Path(__file__).resolve().parent
GENUINE_DIR = ROOT / "eval_data" / "genuine"
MANIP_DIR = ROOT / "eval_data" / "manipulated"
RESULTS_JSON = ROOT / "eval_data" / "eval_50_results.json"
RESULTS_CSV = ROOT / "eval_data" / "eval_50_results.csv"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MANIP_MODES = ("reuse", "crop", "flip", "brightness", "screenshot")
SPLIT_SEED = 42


def _infer_category(filename: str) -> str:
    low = filename.lower()
    if "flood" in low:
        return "Flood"
    if "drought" in low:
        return "Drought"
    if "pest" in low:
        return "Pest"
    return "Healthy"


def _make_manipulated_image(img: Image.Image, mode: str) -> Image.Image:
    """Create a manipulated variant from a real genuine photo."""
    w, h = img.size
    if mode == "reuse":
        return img.copy()
    if mode == "crop":
        mx, my = int(w * 0.12), int(h * 0.12)
        return img.crop((mx, my, max(mx + 10, w - mx), max(my + 10, h - my))).resize((w, h), Image.Resampling.LANCZOS)
    if mode == "flip":
        return img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if mode == "brightness":
        return ImageEnhance.Brightness(img).enhance(1.38)
    if mode == "screenshot":
        inner = img.resize((max(100, int(w * 0.88)), max(80, int(h * 0.84))), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (w, h), (22, 24, 28))
        canvas.paste(inner, ((w - inner.width) // 2, (h - inner.height) // 2))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([0, 0, w - 1, 22], fill=(35, 38, 44))
        return canvas
    return img.copy()


def _metrics_from_predictions(items: list[dict], pred_key: str) -> dict:
    tp = sum(1 for r in items if r["ground_truth"] == "manipulated" and r[pred_key] == "manipulated")
    fn = sum(1 for r in items if r["ground_truth"] == "manipulated" and r[pred_key] == "genuine")
    fp = sum(1 for r in items if r["ground_truth"] == "genuine" and r[pred_key] == "manipulated")
    tn = sum(1 for r in items if r["ground_truth"] == "genuine" and r[pred_key] == "genuine")
    total = tp + fp + tn + fn
    acc = (tp + tn) / total if total else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0

    per_type: dict[str, dict] = {}
    for mode in MANIP_MODES:
        sub = [r for r in items if r["ground_truth"] == "manipulated" and r["transform"] == mode]
        caught = sum(1 for r in sub if r[pred_key] == "manipulated")
        per_type[mode] = {
            "caught": caught,
            "total": len(sub),
            "recall": round(caught / len(sub), 4) if sub else None,
        }

    return {
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "false_positives_on_genuine": fp,
        "genuine_total": fp + tn,
        "recall_per_type": per_type,
    }


def _stratified_pair_split(n_pairs: int, modes_by_idx: list[str], seed: int = SPLIT_SEED) -> dict[int, str]:
    """Stratified split by manipulation type: 60% tune / 40% held-out test (fixed seed)."""
    rng = random.Random(seed)
    by_mode: dict[str, list[int]] = {m: [] for m in MANIP_MODES}
    for i in range(n_pairs):
        by_mode[modes_by_idx[i]].append(i)

    split_map: dict[int, str] = {}
    for mode, idxs in by_mode.items():
        idxs_shuffled = list(idxs)
        rng.shuffle(idxs_shuffled)
        n_test = max(1, int(round(len(idxs_shuffled) * 0.4))) if len(idxs_shuffled) >= 2 else 0
        test_set = set(idxs_shuffled[:n_test])
        for i in idxs_shuffled:
            split_map[i] = "test" if i in test_set else "tune"
    return split_map


def _best_earlier_pair_signals(query_feat: dict, ref_feats: list[dict]) -> dict:
    """Compute the strongest similarity signal for each check across earlier reference claims only."""
    best = {
        "min_dhash_dist": 64,
        "min_mirror_dist": 64,
        "max_orb_inliers": 0,
        "max_orb_good": 0,
        "max_orb_flipped": False,
        "max_clip_cosine": None,
        "matched_dhash_ref": "",
        "matched_mirror_ref": "",
        "matched_orb_ref": "",
        "matched_clip_ref": "",
    }
    if not ref_feats:
        return best

    for ref in ref_feats:
        d_dist = hamming_distance(query_feat["dhash"], ref["dhash"])
        if d_dist < best["min_dhash_dist"]:
            best["min_dhash_dist"] = d_dist
            best["matched_dhash_ref"] = ref["claim_id"]

        m_dist = min(
            hamming_distance(query_feat["mirror_dhash"], ref["dhash"]),
            hamming_distance(query_feat["dhash"], ref["mirror_dhash"]),
        )
        if m_dist < best["min_mirror_dist"]:
            best["min_mirror_dist"] = m_dist
            best["matched_mirror_ref"] = ref["claim_id"]

        if CV2_AVAILABLE:
            orb_res = compute_orb_ransac_score(query_feat["orb"], query_feat["orb_mirror"], ref["orb"])
            if orb_res["inliers"] > best["max_orb_inliers"] or (
                orb_res["inliers"] == best["max_orb_inliers"] and orb_res["good_matches"] > best["max_orb_good"]
            ):
                best["max_orb_inliers"] = orb_res["inliers"]
                best["max_orb_good"] = orb_res["good_matches"]
                best["max_orb_flipped"] = orb_res["flipped"]
                best["matched_orb_ref"] = ref["claim_id"]

        cos = compute_clip_cosine(query_feat["clip_emb"], ref["clip_emb"])
        if cos is not None:
            if best["max_clip_cosine"] is None or cos > best["max_clip_cosine"]:
                best["max_clip_cosine"] = cos
                best["matched_clip_ref"] = ref["claim_id"]

    return best


def _extract_features(claim_id: str, path: Path, use_clip: bool) -> dict:
    with Image.open(path) as im:
        rgb = im.convert("RGB")
        flipped = rgb.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        emb = extract_image_embedding(rgb) if use_clip else None
        return {
            "claim_id": claim_id,
            "path": path,
            "dhash": compute_dhash(rgb),
            "mirror_dhash": compute_dhash(flipped),
            "orb": extract_orb_features(rgb),
            "orb_mirror": extract_orb_features(flipped),
            "clip_emb": emb,
            "clip_ok": emb is not None,
        }


def run_eval_50(use_clip: bool = True) -> dict:
    """Run stratified tuning/held-out evaluation for baseline vs multi-signal manipulation detection."""
    GENUINE_DIR.mkdir(parents=True, exist_ok=True)
    MANIP_DIR.mkdir(parents=True, exist_ok=True)

    genuine_paths = [
        p for p in sorted(GENUINE_DIR.iterdir())
        if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    ]
    if not genuine_paths:
        summary = {
            "note": "Our own test set — no real photos found in eval_data/genuine/ yet.",
            "genuine_count": 0,
            "manipulated_count": 0,
            "needed_for_25_genuine": 25,
            "metrics": _metrics_from_predictions([], "pred_after"),
            "rows": [],
        }
        RESULTS_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        return summary

    selected_genuine = genuine_paths[:25]
    needed = max(0, 25 - len(selected_genuine))

    # Recreate manipulated folder deterministically from selected real photos
    for old in MANIP_DIR.glob("*"):
        if old.is_file():
            old.unlink()

    manip_entries: list[tuple[Path, str, str, int]] = []
    modes_by_idx: list[str] = []
    for idx in range(25):
        src_idx = idx % len(selected_genuine)
        src_path = selected_genuine[src_idx]
        mode = MANIP_MODES[idx % len(MANIP_MODES)]
        modes_by_idx.append(mode)
        with Image.open(src_path) as im:
            m_img = _make_manipulated_image(im.convert("RGB"), mode)
            out_path = MANIP_DIR / f"manip_{idx + 1:02d}_{mode}_{src_path.stem}.jpg"
            m_img.save(out_path, format="JPEG", quality=90)
        manip_entries.append((out_path, mode, _infer_category(src_path.name), src_idx))

    # Stratified split on the 25 source pairs (fixed seed=42)
    split_by_pair = _stratified_pair_split(len(selected_genuine), modes_by_idx[: len(selected_genuine)], seed=SPLIT_SEED)

    # Extract features once per image
    genuine_feats: list[dict] = []
    for idx, p in enumerate(selected_genuine, start=1):
        genuine_feats.append(_extract_features(f"G-{idx:02d}", p, use_clip=use_clip))

    manip_feats: list[dict] = []
    for idx, (m_path, _, _, _) in enumerate(manip_entries, start=1):
        manip_feats.append(_extract_features(f"M-{idx:02d}", m_path, use_clip=use_clip))

    clip_ok_count = sum(1 for f in genuine_feats + manip_feats if f["clip_ok"])
    total_imgs = len(genuine_feats) + len(manip_feats)
    if use_clip and clip_ok_count < total_imgs:
        print(f"[WARN] CLIP embeddings available for {clip_ok_count}/{total_imgs} images.")

    # Compute raw pairwise best signals strictly against EARLIER claims only!
    records: list[dict] = []
    for idx, g_feat in enumerate(genuine_feats):
        earlier_refs = genuine_feats[:idx]
        sig = _best_earlier_pair_signals(g_feat, earlier_refs)
        records.append(
            {
                "claim_id": g_feat["claim_id"],
                "pair_idx": idx,
                "split": split_by_pair[idx],
                "ground_truth": "genuine",
                "transform": "original",
                "file": g_feat["path"].name,
                "category": _infer_category(g_feat["path"].name),
                "clip_available": bool(g_feat["clip_ok"]),
                **sig,
            }
        )

    for idx, (m_feat, (_, mode, cat, src_idx)) in enumerate(zip(manip_feats, manip_entries)):
        # Compared strictly against earlier genuine claims pool (never other manipulated claims)
        sig = _best_earlier_pair_signals(m_feat, genuine_feats)
        records.append(
            {
                "claim_id": m_feat["claim_id"],
                "pair_idx": src_idx,
                "split": split_by_pair[src_idx],
                "ground_truth": "manipulated",
                "transform": mode,
                "file": m_feat["path"].name,
                "category": cat,
                "clip_available": bool(m_feat["clip_ok"]),
                **sig,
            }
        )

    # ------------------------------------------------------------------
    # Tune thresholds STRICTLY on split == "tune" (NEVER touch "test"!)
    # ------------------------------------------------------------------
    tune_records = [r for r in records if r["split"] == "tune"]
    test_records = [r for r in records if r["split"] == "test"]

    best_params = {
        "dhash_threshold": DUPLICATE_HAMMING_THRESHOLD,
        "mirror_threshold": 5,
        "orb_inlier_threshold": 18 if CV2_AVAILABLE else None,
        "clip_threshold": 0.96 if (use_clip and clip_ok_count == total_imgs) else None,
    }
    best_key = (-1.0, -999, -1.0, -1, -1.0)  # (f1, -fp, recall, orb_thr, clip_thr) for conservative margin on ties

    mirror_grid = [5, 6, 8]
    orb_grid = [12, 15, 18, 22, 28, 35, 50] if CV2_AVAILABLE else [None]
    clip_grid: list[Optional[float]] = (
        [0.93, 0.94, 0.95, 0.96, 0.97, 0.98, 0.99]
        if (use_clip and clip_ok_count >= 10)
        else [None]
    )

    for m_thr in mirror_grid:
        for o_thr in orb_grid:
            for c_thr in clip_grid:
                tmp_preds = []
                for r in tune_records:
                    ev = evaluate_pair_signals(
                        dhash_dist=r["min_dhash_dist"],
                        mirror_dist=r["min_mirror_dist"],
                        orb_good=r["max_orb_good"],
                        orb_inliers=r["max_orb_inliers"],
                        orb_flipped=r["max_orb_flipped"],
                        clip_cosine=r["max_clip_cosine"],
                        dhash_threshold=DUPLICATE_HAMMING_THRESHOLD,
                        mirror_threshold=m_thr,
                        orb_inlier_threshold=o_thr,
                        clip_threshold=c_thr,
                    )
                    tmp_preds.append(
                        {
                            "ground_truth": r["ground_truth"],
                            "transform": r["transform"],
                            "pred": "manipulated" if ev["is_duplicate"] else "genuine",
                        }
                    )
                met = _metrics_from_predictions(tmp_preds, "pred")
                # Prefer higher ORB/CLIP thresholds and lower mirror threshold on ties (fewer future false positives)
                key = (met["f1"], -met["fp"], met["recall"], (o_thr or 0), (c_thr or 0.0) - (m_thr * 0.0001))
                if key > best_key:
                    best_key = key
                    best_params = {
                        "dhash_threshold": DUPLICATE_HAMMING_THRESHOLD,
                        "mirror_threshold": m_thr,
                        "orb_inlier_threshold": o_thr,
                        "clip_threshold": c_thr,
                    }

    # Apply frozen baseline (dhash <= 5) and frozen tuned multi-signal thresholds to ALL records
    rows: list[dict] = []
    for r in records:
        before_flag = r["min_dhash_dist"] <= DUPLICATE_HAMMING_THRESHOLD
        after_ev = evaluate_pair_signals(
            dhash_dist=r["min_dhash_dist"],
            mirror_dist=r["min_mirror_dist"],
            orb_good=r["max_orb_good"],
            orb_inliers=r["max_orb_inliers"],
            orb_flipped=r["max_orb_flipped"],
            clip_cosine=r["max_clip_cosine"],
            dhash_threshold=best_params["dhash_threshold"],
            mirror_threshold=best_params["mirror_threshold"],
            orb_inlier_threshold=best_params["orb_inlier_threshold"],
            clip_threshold=best_params["clip_threshold"],
        )
        rows.append(
            {
                "claim_id": r["claim_id"],
                "split": r["split"],
                "ground_truth": r["ground_truth"],
                "transform": r["transform"],
                "file": r["file"],
                "category": r["category"],
                "clip_available": r["clip_available"],
                "min_dhash_dist": int(r["min_dhash_dist"]),
                "min_mirror_dist": int(r["min_mirror_dist"]),
                "orb_good_matches": int(r["max_orb_good"]),
                "orb_inliers": int(r["max_orb_inliers"]),
                "orb_flipped": bool(r["max_orb_flipped"]),
                "clip_cosine": round(float(r["max_clip_cosine"]), 4) if r["max_clip_cosine"] is not None else None,
                "pred_before": "manipulated" if before_flag else "genuine",
                "pred_after": "manipulated" if after_ev["is_duplicate"] else "genuine",
                "checks_fired": "; ".join(after_ev["checks_fired"]),
                "reason": after_ev["reason"],
                "correct_after": (after_ev["is_duplicate"] == (r["ground_truth"] == "manipulated")),
            }
        )

    tune_rows = [x for x in rows if x["split"] == "tune"]
    test_rows = [x for x in rows if x["split"] == "test"]

    heldout_before = _metrics_from_predictions(test_rows, "pred_before")
    heldout_after = _metrics_from_predictions(test_rows, "pred_after")
    tune_before = _metrics_from_predictions(tune_rows, "pred_before")
    tune_after = _metrics_from_predictions(tune_rows, "pred_after")
    full_after = _metrics_from_predictions(rows, "pred_after")

    summary = {
        "note": (
            "Our own small test set (25 real photos from eval_data/genuine + 25 script-generated manipulated variants). "
            "Thresholds chosen on the stratified tuning split ONLY (seed=42); final metrics reported on held-out test split ONLY."
        ),
        "split_seed": SPLIT_SEED,
        "genuine_count": len(selected_genuine),
        "manipulated_count": len(manip_entries),
        "needed_for_25_genuine": needed,
        "cv2_available": CV2_AVAILABLE,
        "used_clip": use_clip,
        "clip_ok_images": clip_ok_count,
        "total_images": total_imgs,
        "tune_count": len(tune_rows),
        "heldout_test_count": len(test_rows),
        "chosen_thresholds_from_tune_only": best_params,
        "heldout_before_dhash_only": heldout_before,
        "heldout_after_multisignal": heldout_after,
        "tune_before_dhash_only": tune_before,
        "tune_after_multisignal": tune_after,
        # Keep top-level `metrics` equal to held-out after for strict honesty
        "metrics": heldout_after,
        "full_set_after_reference_only": full_after,
        "rows": rows,
    }

    RESULTS_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    pd.DataFrame(rows).to_csv(RESULTS_CSV, index=False)

    print("=== HarvestProof 50-Claim Evaluation (Stratified Split, Seed=42) ===")
    print(f"Real genuine: {len(selected_genuine)}/25 | Manipulated: {len(manip_entries)}/25 | CLIP OK: {clip_ok_count}/{total_imgs} | CV2: {CV2_AVAILABLE}")
    print(f"Split sizes : tune={len(tune_rows)} claims | held-out test={len(test_rows)} claims")
    print(f"Tuned thresholds (from TUNE split ONLY): {best_params}")

    def _print_block(label: str, m: dict) -> None:
        print(f"\n[{label}]")
        print(f"  Accuracy={m['accuracy']:.1%} | Precision={m['precision']:.1%} | Recall={m['recall']:.1%} | F1={m['f1']:.1%}")
        print(f"  Confusion: TP={m['tp']}, FN={m['fn']}, FP={m['fp']}, TN={m['tn']} (genuine FPs: {m['false_positives_on_genuine']}/{m['genuine_total']})")
        for mode, st in m["recall_per_type"].items():
            rec_txt = f"{st['recall']:.1%}" if st["recall"] is not None else "N/A"
            print(f"    {mode:<11}: {st['caught']}/{st['total']} ({rec_txt})")

    _print_block("TUNING SPLIT - BEFORE (dhash <= 5)", tune_before)
    _print_block("TUNING SPLIT - AFTER (multi-signal)", tune_after)
    _print_block("HELD-OUT TEST SPLIT - BEFORE (dhash <= 5)", heldout_before)
    _print_block("HELD-OUT TEST SPLIT - AFTER (multi-signal)", heldout_after)
    print(f"\nSaved to {RESULTS_JSON} and {RESULTS_CSV}")
    return summary


if __name__ == "__main__":
    run_eval_50(use_clip=True)
