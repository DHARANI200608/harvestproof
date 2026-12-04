import sys
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

MODEL_NAME = "openai/clip-vit-base-patch32"

PROMPTS = {
    "healthy": "a photo of a healthy green crop field",
    "flood": "a photo of a crop field flooded with water",
    "drought": "a photo of a dry cracked field with drought damaged crops",
    "pest": "a photo of a crop field damaged by pests",
}

_model = None
_processor = None


def _load():
    global _model, _processor
    if _model is None:
        _model = CLIPModel.from_pretrained(MODEL_NAME)
        _processor = CLIPProcessor.from_pretrained(MODEL_NAME)
        _model.eval()


def predict_damage(image):
    """Returns (label, confidence, all_scores) for one PIL image."""
    _load()
    classes = list(PROMPTS.keys())
    texts = [PROMPTS[c] for c in classes]
    image = image.convert("RGB")
    inputs = _processor(text=texts, images=image, return_tensors="pt", padding=True)
    with torch.no_grad():
        out = _model(**inputs)
    probs = out.logits_per_image.softmax(dim=1)[0]
    scores = {c: float(probs[i]) for i, c in enumerate(classes)}
    best = max(scores, key=scores.get)
    return best, scores[best], scores


if __name__ == "__main__":
    path = sys.argv[1]
    label, conf, scores = predict_damage(Image.open(path))
    print("Prediction:", label, f"({conf * 100:.0f}%)")
    for name, value in scores.items():
        print(f"  {name}: {value * 100:.0f}%")
