import os
import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

TEST_DIR = os.path.join("dataset", "test")
EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")

PROMPTS = {
    "healthy": "a photo of a healthy green crop field",
    "flood": "a photo of a crop field flooded with water",
    "drought": "a photo of a dry cracked field with drought damaged crops",
    "pest": "a photo of a crop field damaged by pests",
}

print("Loading CLIP model (first run downloads about 600 MB)...")
model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
model.eval()

classes = list(PROMPTS.keys())
texts = [PROMPTS[c] for c in classes]

total = 0
correct = 0

for true_label in classes:
    folder = os.path.join(TEST_DIR, true_label)
    if not os.path.isdir(folder):
        continue

    files = [f for f in os.listdir(folder) if f.lower().endswith(EXTENSIONS)]
    if len(files) == 0:
        print(f"{true_label}: no images")
        continue

    ok = 0
    wrong = []
    for name in files:
        try:
            img = Image.open(os.path.join(folder, name)).convert("RGB")
        except Exception:
            print(f"    skipped unreadable file: {name}")
            continue
        inputs = processor(text=texts, images=img, return_tensors="pt", padding=True)
        with torch.no_grad():
            out = model(**inputs)
        probs = out.logits_per_image.softmax(dim=1)[0]
        pred = classes[int(probs.argmax())]
        if pred == true_label:
            ok += 1
        else:
            wrong.append((name, pred))

    count = ok + len(wrong)
    total += count
    correct += ok
    if count > 0:
        print(f"{true_label}: {ok}/{count} correct ({100 * ok / count:.0f}%)")
    for name, pred in wrong:
        print(f"    {name} -> predicted {pred}")

if total > 0:
    print(f"\nOverall accuracy: {correct}/{total} ({100 * correct / total:.0f}%)")
