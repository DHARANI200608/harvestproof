"""Evaluate zero-shot CLIP on dataset/eval/paddy with 95% Wilson ranges and confusion matrix."""

import math
from pathlib import Path

import pandas as pd
from PIL import Image

from ai_model import predict_photo_zeroshot
from probe import DATASET_DIR, IMAGE_EXTENSIONS, PROBE_CLASSES


def wilson_ci(successes: int, total: int, z: float = 1.96) -> tuple[float, float]:
    """Compute 95% Wilson score confidence interval (lower, upper) in [0, 1]."""
    if total == 0:
        return 0.0, 0.0
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2.0 * total)) / denom
    half_width = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * total)) / total)) / denom
    return max(0.0, center - half_width), min(1.0, center + half_width)


def run_eval(dataset_dir: Path = DATASET_DIR) -> None:
    """Run zero-shot CLIP across healthy, flood, and drought paddy folders and export CSVs."""
    records: list[dict] = []
    for true_cls in PROBE_CLASSES:
        cls_dir = dataset_dir / true_cls
        if not cls_dir.exists():
            continue
        for img_path in sorted(cls_dir.iterdir()):
            if not (img_path.is_file() and img_path.suffix.lower() in IMAGE_EXTENSIONS):
                continue
            with Image.open(img_path) as im:
                pred = predict_photo_zeroshot(im)
            if not pred.get("available"):
                print(f"Stopping evaluation: {pred.get('note')}")
                return
            records.append(
                {
                    "file": str(img_path.relative_to(dataset_dir)),
                    "true_class": true_cls,
                    "pred_class": pred["label"],
                    "confidence": pred["confidence"],
                    "correct": int(pred["label"] == true_cls),
                }
            )

    if not records:
        print(
            f"No evaluation images found under '{dataset_dir}'.\n"
            "Add your hand-checked paddy photos into healthy/, flood/, and drought/ first."
        )
        return

    df = pd.DataFrame(records)
    out_csv = Path(__file__).resolve().parent / "eval_ai_results.csv"
    df.to_csv(out_csv, index=False)

    print("=== Zero-Shot CLIP Evaluation (dataset/eval/paddy) ===")
    summary_rows: list[dict] = []
    for cls in PROBE_CLASSES:
        sub = df[df["true_class"] == cls]
        n = len(sub)
        k = int(sub["correct"].sum()) if n > 0 else 0
        acc = (k / n) if n > 0 else 0.0
        lo, hi = wilson_ci(k, n)
        summary_rows.append(
            {
                "class": cls,
                "correct": k,
                "total": n,
                "accuracy": round(acc, 4),
                "wilson_95_low": round(lo, 4),
                "wilson_95_high": round(hi, 4),
            }
        )
        print(f"  {cls:<8}: {k}/{n} ({acc:.1%}) | 95% Wilson CI: [{lo:.1%}, {hi:.1%}]")

    total_k = int(df["correct"].sum())
    total_n = len(df)
    tot_lo, tot_hi = wilson_ci(total_k, total_n)
    print(f"  Overall : {total_k}/{total_n} ({total_k / total_n:.1%}) | 95% Wilson CI: [{tot_lo:.1%}, {tot_hi:.1%}]")

    confusion = pd.crosstab(df["true_class"], df["pred_class"], margins=True)
    conf_csv = Path(__file__).resolve().parent / "eval_ai_confusion.csv"
    confusion.to_csv(conf_csv)
    pd.DataFrame(summary_rows).to_csv(Path(__file__).resolve().parent / "eval_ai_summary.csv", index=False)

    print("\nConfusion Table:")
    print(confusion)
    print(f"\nSaved per-photo results to {out_csv} and confusion table to {conf_csv}.")


if __name__ == "__main__":
    run_eval()
