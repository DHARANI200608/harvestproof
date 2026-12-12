import csv
import math
import os
import sys

from PIL import Image

from ai_model import predict_damage

root = sys.argv[1] if len(sys.argv) > 1 else os.path.join("dataset", "eval", "paddy")
EXTS = (".jpg", ".jpeg", ".png", ".webp")
CLASSES = ["healthy", "flood", "drought"]
LABELS = ["healthy", "flood", "drought", "pest"]


def wilson(k, n, z=1.96):
    """95 percent range for a proportion. Shows how uncertain a small test is."""
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - margin), min(1.0, centre + margin)


rows = []
for true in CLASSES:
    folder = os.path.join(root, true)
    if not os.path.isdir(folder):
        continue
    for name in sorted(os.listdir(folder)):
        if not name.lower().endswith(EXTS):
            continue
        try:
            img = Image.open(os.path.join(folder, name)).convert("RGB")
        except Exception:
            print("skipped", name)
            continue
        pred, conf, _ = predict_damage(img)
        rows.append((true, name, pred, conf))
        print(true, name, "->", pred, f"{conf * 100:.0f}%")

print("\nRESULTS for", root)
total_ok = 0
total = 0
class_acc = []
for true in CLASSES:
    mine = [r for r in rows if r[0] == true]
    if not mine:
        continue
    ok = sum(1 for r in mine if r[2] == true)
    low, high = wilson(ok, len(mine))
    print(f"  {true}: {ok}/{len(mine)} correct ({100 * ok / len(mine):.0f}%), 95% range {100 * low:.0f}% to {100 * high:.0f}%")
    class_acc.append(ok / len(mine))
    total_ok += ok
    total += len(mine)

if total:
    print(f"  Overall: {total_ok}/{total} ({100 * total_ok / total:.0f}%)")
    print(f"  Average of the three class accuracies: {100 * sum(class_acc) / len(class_acc):.0f}%")

print("\nWHAT THE AI SAID (rows = true class, columns = AI answer)")
print("  " + "".join(f"{label:>10}" for label in LABELS))
for true in CLASSES:
    counts = [sum(1 for r in rows if r[0] == true and r[2] == label) for label in LABELS]
    print(f"{true:>9}" + "".join(f"{c:>10}" for c in counts))

with open("eval_paddy_results.csv", "w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f)
    writer.writerow(["true_class", "file", "ai_answer", "confidence"])
    for true, name, pred, conf in rows:
        writer.writerow([true, name, pred, round(conf, 3)])
print("\nSaved eval_paddy_results.csv")