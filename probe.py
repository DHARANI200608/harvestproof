"""Logistic regression linear probe trained on CLIP image features (paddy dataset)."""

from pathlib import Path
from typing import Optional

import joblib
import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import LeaveOneOut

from ai_model import extract_image_embedding

DATASET_DIR = Path(__file__).resolve().parent / "dataset" / "eval" / "paddy"
PROBE_MODEL_PATH = Path(__file__).resolve().parent / "paddy_probe.joblib"
PROBE_CLASSES = ("healthy", "flood", "drought")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def load_paddy_dataset(dataset_dir: Path = DATASET_DIR) -> tuple[list[Path], list[str]]:
    """Collect image paths and labels from dataset/eval/paddy/{healthy,flood,drought}."""
    paths: list[Path] = []
    labels: list[str] = []
    for cls in PROBE_CLASSES:
        cls_dir = dataset_dir / cls
        if not cls_dir.exists():
            continue
        for item in sorted(cls_dir.iterdir()):
            if item.is_file() and item.suffix.lower() in IMAGE_EXTENSIONS:
                paths.append(item)
                labels.append(cls)
    return paths, labels


def train_and_evaluate_probe(
    dataset_dir: Path = DATASET_DIR,
    save_path: Path = PROBE_MODEL_PATH,
) -> dict:
    """Extract CLIP features, evaluate LogisticRegression with LOO-CV, and save model."""
    paths, labels = load_paddy_dataset(dataset_dir)
    if len(paths) < 6 or len(set(labels)) < 2:
        return {
            "trained": False,
            "error": (
                f"Insufficient dataset in '{dataset_dir}'. "
                "Add labeled images under healthy/, flood/, and drought/ first."
            ),
        }

    embeddings: list[np.ndarray] = []
    valid_labels: list[str] = []
    for img_path, label in zip(paths, labels):
        with Image.open(img_path) as im:
            emb = extract_image_embedding(im)
        if emb is None:
            return {"trained": False, "error": "CLIP embedding extraction unavailable."}
        embeddings.append(emb)
        valid_labels.append(label)

    x_arr = np.vstack(embeddings)
    y_arr = np.array(valid_labels)

    loo = LeaveOneOut()
    y_true: list[str] = []
    y_pred: list[str] = []
    for train_idx, test_idx in loo.split(x_arr):
        clf = LogisticRegression(max_iter=1000, random_state=42)
        clf.fit(x_arr[train_idx], y_arr[train_idx])
        pred = clf.predict(x_arr[test_idx])[0]
        y_true.append(str(y_arr[test_idx][0]))
        y_pred.append(str(pred))

    loo_correct = sum(1 for t_val, p_val in zip(y_true, y_pred) if t_val == p_val)
    loo_accuracy = loo_correct / len(y_true)

    final_clf = LogisticRegression(max_iter=1000, random_state=42)
    final_clf.fit(x_arr, y_arr)

    artifact = {
        "model": final_clf,
        "classes": list(final_clf.classes_),
        "loo_accuracy": round(loo_accuracy, 4),
        "loo_correct": loo_correct,
        "n_samples": len(y_true),
    }
    joblib.dump(artifact, save_path)

    return {
        "trained": True,
        "save_path": str(save_path),
        "n_samples": len(y_true),
        "loo_correct": loo_correct,
        "loo_accuracy": round(loo_accuracy, 4),
        "classes": list(final_clf.classes_),
    }


def predict_claim_probe(
    images: list[Image.Image],
    model_path: Path = PROBE_MODEL_PATH,
) -> dict:
    """Predict claim-level damage class from saved CLIP linear probe, if trained."""
    if not model_path.exists():
        return {
            "available": False,
            "label": "Not trained",
            "confidence": 0.0,
            "loo_accuracy": None,
            "note": "Probe model not trained yet. Add dataset/eval/paddy images and run python probe.py.",
        }

    try:
        artifact = joblib.load(model_path)
        clf: LogisticRegression = artifact["model"]
        classes: list[str] = list(clf.classes_)
    except Exception as exc:
        return {
            "available": False,
            "label": "Unavailable",
            "confidence": 0.0,
            "loo_accuracy": None,
            "note": f"Could not load probe model: {exc}",
        }

    probs_list: list[np.ndarray] = []
    for img in images:
        emb = extract_image_embedding(img)
        if emb is None:
            continue
        probs = clf.predict_proba(emb.reshape(1, -1))[0]
        probs_list.append(probs)

    if not probs_list:
        return {
            "available": False,
            "label": "Unavailable",
            "confidence": 0.0,
            "loo_accuracy": artifact.get("loo_accuracy"),
            "note": "CLIP features unavailable for probe prediction.",
        }

    mean_probs = np.mean(np.vstack(probs_list), axis=0)
    best_idx = int(np.argmax(mean_probs))
    return {
        "available": True,
        "label": str(classes[best_idx]),
        "confidence": round(float(mean_probs[best_idx]), 4),
        "scores": {str(c): round(float(p), 4) for c, p in zip(classes, mean_probs)},
        "loo_accuracy": artifact.get("loo_accuracy"),
        "n_samples": artifact.get("n_samples"),
        "note": (
            f"Trained on {artifact.get('n_samples', '?')} paddy photos "
            f"(LOO accuracy: {artifact.get('loo_accuracy', 0.0):.1%})."
        ),
    }


if __name__ == "__main__":
    summary = train_and_evaluate_probe()
    if summary.get("trained"):
        print(
            f"Probe saved to {summary['save_path']} | "
            f"Samples: {summary['n_samples']} | "
            f"LOO accuracy: {summary['loo_correct']}/{summary['n_samples']} "
            f"({summary['loo_accuracy']:.1%})"
        )
    else:
        print(summary.get("error", "Probe training skipped."))
