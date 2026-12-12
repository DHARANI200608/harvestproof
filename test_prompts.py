import os

import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

TEST_DIR = os.path.join("dataset", "test")
EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")

# the prompts the app uses today
OLD_PROMPTS = {
    "healthy": ["a photo of a healthy green crop field"],
    "flood": ["a photo of a crop field flooded with water"],
    "drought": ["a photo of a dry cracked field with drought damaged crops"],
    "pest": ["a photo of a crop field damaged by pests"],
}

# five descriptions for each damage type
NEW_PROMPTS = {
    "healthy": [
        "a photo of a healthy green crop field",
        "green healthy crops growing in a farm field",
        "a lush green farm with healthy plants",
        "a field of healthy crops with green leaves",
        "a well grown green paddy field",
    ],
    "flood": [
        "a photo of a crop field flooded with water",
        "crops standing in floodwater in a farm field",
        "a farm field submerged under water after heavy rain",
        "waterlogged agricultural land with damaged crops",
        "an aerial view of flooded farmland",
    ],
    "drought": [
        "a photo of a dry cracked field with drought damaged crops",
        "dry cracked soil in a farm field with no water",
        "wilted dried crops in a parched field",
        "a drought affected farm with cracked dry ground",
        "a barren dried up farm field in a dry season",
    ],
    "pest": [
        "a photo of a crop field damaged by pests",
        "crop plants eaten by insects with brown damaged leaves",
        "patches of dried yellow crops caused by insect attack",
        "pest infestation damaging crop leaves",
        "a farm field with brown burnt patches of plants",
    ],
}

print("Loading CLIP model...")
model = CLIPModel.from_pretrained("openai/clip-vit-base-patch32")
processor = CLIPProcessor.from_pretrained("openai/clip-vit-base-patch32")
model.eval()

# load every test image once
samples = []
for true_label in OLD_PROMPTS:
    folder = os.path.join(TEST_DIR, true_label)
    if not os.path.isdir(folder):
        continue
    for name in os.listdir(folder):
        if name.lower().endswith(EXTENSIONS):
            try:
                img = Image.open(os.path.join(folder, name)).convert("RGB")
            except Exception:
                continue
            samples.append((true_label, name, img))
print(f"Loaded {len(samples)} test images.\n")


def predict(image, prompt_dict):
    classes = list(prompt_dict.keys())
    texts = []
    owner = []
    for c in classes:
        for p in prompt_dict[c]:
            texts.append(p)
            owner.append(c)
    inputs = processor(text=texts, images=image, return_tensors="pt", padding=True)
    with torch.no_grad():
        out = model(**inputs)
    logits = out.logits_per_image[0]
    scores = []
    for c in classes:
        idx = [i for i, o in enumerate(owner) if o == c]
        scores.append(logits[idx].mean())
    probs = torch.stack(scores).softmax(dim=0)
    return classes[int(probs.argmax())]


def evaluate(title, prompt_dict):
    print("=" * 50)
    print(title)
    per_class = {}
    for true_label, name, img in samples:
        pred = predict(img, prompt_dict)
        stats = per_class.setdefault(true_label, [0, 0])
        stats[1] += 1
        if pred == true_label:
            stats[0] += 1

    total_ok = sum(s[0] for s in per_class.values())
    total = sum(s[1] for s in per_class.values())
    class_scores = []
    for label, (ok, count) in per_class.items():
        print(f"  {label}: {ok}/{count} correct ({100 * ok / count:.0f}%)")
        class_scores.append(ok / count)

    overall = 100 * total_ok / total
    balanced = 100 * sum(class_scores) / len(class_scores)
    print(f"  Overall accuracy: {total_ok}/{total} ({overall:.0f}%)")
    print(f"  Average of class accuracies: {balanced:.0f}%")
    print()


evaluate("OLD: one prompt per class", OLD_PROMPTS)
evaluate("NEW: five prompts per class", NEW_PROMPTS)