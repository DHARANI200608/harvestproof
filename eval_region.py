"""Evaluate HSV affected-area indicator across dataset/eval/paddy classes."""

from pathlib import Path

import pandas as pd
from PIL import Image

from probe import DATASET_DIR, IMAGE_EXTENSIONS, PROBE_CLASSES
from region import HEALTHY_MAX_PERCENT, MIXED_MAX_PERCENT, analyze_region


def run_region_eval(dataset_dir: Path = DATASET_DIR) -> None:
    """Compute min, max, and mean affected_percent per paddy class."""
    records: list[dict] = []
    for true_cls in PROBE_CLASSES:
        cls_dir = dataset_dir / true_cls
        if not cls_dir.exists():
            continue
        for img_path in sorted(cls_dir.iterdir()):
            if not (img_path.is_file() and img_path.suffix.lower() in IMAGE_EXTENSIONS):
                continue
            with Image.open(img_path) as im:
                res = analyze_region(im)
            records.append(
                {
                    "file": str(img_path.relative_to(dataset_dir)),
                    "true_class": true_cls,
                    "affected_percent": res["affected_percent"],
                    "band": res["band"],
                    "sky_removed_percent": res["sky_removed_percent"],
                }
            )

    if not records:
        print(
            f"No evaluation images found under '{dataset_dir}'.\n"
            "Add your hand-checked paddy photos into healthy/, flood/, and drought/ first."
        )
        return

    df = pd.DataFrame(records)
    out_csv = Path(__file__).resolve().parent / "eval_region_results.csv"
    df.to_csv(out_csv, index=False)

    print("=== HSV Affected-Area Indicator Evaluation (dataset/eval/paddy) ===")
    print(
        f"Note: Band thresholds (<{HEALTHY_MAX_PERCENT:.0f}%, {HEALTHY_MAX_PERCENT:.0f}-{MIXED_MAX_PERCENT:.0f}%, "
        f">={MIXED_MAX_PERCENT:.0f}%) were chosen from this dataset."
    )
    for cls in PROBE_CLASSES:
        sub = df[df["true_class"] == cls]["affected_percent"]
        if len(sub) == 0:
            print(f"  {cls:<8}: 0 images")
            continue
        print(
            f"  {cls:<8}: n={len(sub):>2} | min={sub.min():5.1f}% | "
            f"max={sub.max():5.1f}% | mean={sub.mean():5.1f}%"
        )
    print(f"\nSaved per-photo region results to {out_csv}.")


if __name__ == "__main__":
    run_region_eval()
