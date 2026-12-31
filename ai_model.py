"""Zero-shot CLIP damage assessment and feature extraction for HarvestProof."""

from collections import Counter
from typing import Optional

import numpy as np
from PIL import Image

CLIP_MODEL_NAME = "openai/clip-vit-base-patch32"
LOW_CONFIDENCE_THRESHOLD = 0.45

# Five descriptive text prompts per class (not tuned on the test dataset).
CLASS_PROMPTS: dict[str, list[str]] = {
    "healthy": [
        "a healthy green paddy rice field with upright plants",
        "vibrant green rice crop growing normally in a farm field",
        "healthy agricultural crop field with lush green leaves",
        "undamaged green paddy plants in shallow normal irrigation water",
        "thriving green rice crop canopy without flood or drought stress",
    ],
    "flood": [
        "a flooded rice paddy field where crop plants are submerged under deep water",
        "agricultural field completely covered by floodwater looking like a lake",
        "severe flood damage in a farm with drowned crops under muddy water",
        "overflowing flood water submerging paddy rice crops",
        "waterlogged crop field destroyed by heavy flooding",
    ],
    "drought": [
        "a drought damaged rice field with dry cracked soil and withered brown plants",
        "parched agricultural crop drying out from lack of rain",
        "yellow and brown dried paddy crop suffering from severe drought",
        "dry barren cracked farmland with wilted and dead crop plants",
        "water stressed rice field turning brown in dry weather",
    ],
    "pest": [
        "crop leaves damaged by insects, caterpillars, or pest infestation",
        "rice plants with chewed leaves, spots, and blight from crop pests",
        "close up of agricultural plant foliage eaten or diseased by pests",
        "pest infested crop field with patchy discolored and damaged leaves",
        "insect and disease damage on paddy crop stems and leaves",
    ],
}

_MODEL_CACHE: dict = {}


def _to_tensor(output):
    """Handle both Tensor and ModelOutput objects returned across transformers versions."""
    if hasattr(output, "pooler_output") and output.pooler_output is not None:
        return output.pooler_output
    return output


def load_clip_resources():
    """Load and cache CLIP model, processor, and averaged class text embeddings."""
    if "error" in _MODEL_CACHE:
        return None, None, None, _MODEL_CACHE["error"]
    if "model" in _MODEL_CACHE:
        return (
            _MODEL_CACHE["model"],
            _MODEL_CACHE["processor"],
            _MODEL_CACHE["class_embeddings"],
            None,
        )

    try:
        import torch
        from transformers import CLIPModel, CLIPProcessor

        device = "cuda" if torch.cuda.is_available() else "cpu"
        processor = CLIPProcessor.from_pretrained(CLIP_MODEL_NAME)
        model = CLIPModel.from_pretrained(CLIP_MODEL_NAME).to(device)
        model.eval()

        class_embeddings = {}
        with torch.no_grad():
            for class_name, prompts in CLASS_PROMPTS.items():
                inputs = processor(text=prompts, return_tensors="pt", padding=True).to(device)
                text_feats = _to_tensor(model.get_text_features(**inputs))
                text_feats = text_feats / text_feats.norm(dim=-1, keepdim=True)
                mean_feat = text_feats.mean(dim=0)
                mean_feat = mean_feat / mean_feat.norm(dim=-1, keepdim=True)
                class_embeddings[class_name] = mean_feat

        _MODEL_CACHE["model"] = model
        _MODEL_CACHE["processor"] = processor
        _MODEL_CACHE["class_embeddings"] = class_embeddings
        _MODEL_CACHE["device"] = device
        return model, processor, class_embeddings, None
    except Exception as exc:
        err_msg = f"CLIP model unavailable ({type(exc).__name__}: {exc})"
        _MODEL_CACHE["error"] = err_msg
        return None, None, None, err_msg


def extract_image_embedding(image: Image.Image) -> Optional[np.ndarray]:
    """Return an L2-normalized 512-dim CLIP image embedding, or None if unavailable."""
    model, processor, _, err = load_clip_resources()
    if err is not None or model is None:
        return None

    import torch

    device = _MODEL_CACHE["device"]
    inputs = processor(images=image.convert("RGB"), return_tensors="pt").to(device)
    with torch.no_grad():
        img_feat = _to_tensor(model.get_image_features(**inputs))
        img_feat = img_feat / img_feat.norm(dim=-1, keepdim=True)
    return img_feat.squeeze(0).cpu().numpy().astype(np.float32)


def predict_photo_zeroshot(image: Image.Image) -> dict:
    """Predict crop condition for a single photo using 5-prompt averaged CLIP zero-shot."""
    model, processor, class_embeddings, err = load_clip_resources()
    if err is not None or model is None:
        return {
            "available": False,
            "label": "Unavailable",
            "confidence": 0.0,
            "scores": {},
            "note": err,
        }

    import torch

    device = _MODEL_CACHE["device"]
    inputs = processor(images=image.convert("RGB"), return_tensors="pt").to(device)
    with torch.no_grad():
        img_feat = _to_tensor(model.get_image_features(**inputs))
        img_feat = img_feat / img_feat.norm(dim=-1, keepdim=True)
        logit_scale = model.logit_scale.exp().clamp(max=100.0)

        class_names = list(class_embeddings.keys())
        text_matrix = torch.stack([class_embeddings[c] for c in class_names], dim=0)
        logits = logit_scale * (img_feat @ text_matrix.T).squeeze(0)
        probs = torch.softmax(logits, dim=-1).cpu().numpy()

    scores = {name: round(float(prob), 4) for name, prob in zip(class_names, probs)}
    best_label = max(scores, key=scores.get)
    return {
        "available": True,
        "label": best_label,
        "confidence": round(float(scores[best_label]), 4),
        "scores": scores,
        "note": "",
    }


def assess_claim_photos(
    images_by_slot: dict[str, Image.Image],
    claimed_damage: str,
) -> dict:
    """Run zero-shot CLIP per photo, aggregate claim prediction, and compute risk flags."""
    per_photo: dict[str, dict] = {}
    class_names = list(CLASS_PROMPTS.keys())
    summed_scores = {cls: 0.0 for cls in class_names}
    available_count = 0

    for slot, img in images_by_slot.items():
        res = predict_photo_zeroshot(img)
        per_photo[slot] = res
        if res["available"]:
            available_count += 1
            for cls in class_names:
                summed_scores[cls] += res["scores"].get(cls, 0.0)

    if available_count == 0:
        first_note = next(iter(per_photo.values()), {}).get("note", "CLIP unavailable.")
        return {
            "available": False,
            "claim_label": "Unavailable",
            "claim_confidence": 0.0,
            "mean_scores": {},
            "per_photo": per_photo,
            "disagrees_with_claim": False,
            "photos_disagree": False,
            "low_confidence": True,
            "flags": [f"AI check unavailable: {first_note}"],
        }

    mean_scores = {cls: round(summed_scores[cls] / available_count, 4) for cls in class_names}
    claim_label = max(mean_scores, key=mean_scores.get)
    claim_confidence = round(float(mean_scores[claim_label]), 4)

    photo_labels = [res["label"] for res in per_photo.values() if res["available"]]
    unique_labels = set(photo_labels)
    label_counts = Counter(photo_labels)
    majority_label, majority_count = label_counts.most_common(1)[0]

    claimed_norm = claimed_damage.strip().lower()
    disagrees_with_claim = claim_label != claimed_norm
    photos_disagree = len(unique_labels) > 1
    low_confidence = claim_confidence < LOW_CONFIDENCE_THRESHOLD

    flags: list[str] = []
    if disagrees_with_claim:
        flags.append(
            f"AI zero-shot predicts '{claim_label}' ({claim_confidence:.0%}), "
            f"which differs from claimed '{claimed_damage}'."
        )
    if photos_disagree:
        flags.append(
            f"Photos disagree across slots (majority '{majority_label}' in "
            f"{majority_count}/{available_count} photos)."
        )
    if low_confidence:
        flags.append(
            f"Low AI confidence ({claim_confidence:.0%} < {LOW_CONFIDENCE_THRESHOLD:.0%})."
        )

    return {
        "available": True,
        "claim_label": claim_label,
        "claim_confidence": claim_confidence,
        "mean_scores": mean_scores,
        "per_photo": per_photo,
        "disagrees_with_claim": disagrees_with_claim,
        "photos_disagree": photos_disagree,
        "low_confidence": low_confidence,
        "flags": flags,
    }
