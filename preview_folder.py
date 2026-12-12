import os
import sys
from PIL import Image, ImageDraw

folder = sys.argv[1]
exts = (".jpg", ".jpeg", ".png", ".webp")
files = [f for f in sorted(os.listdir(folder)) if f.lower().endswith(exts)]

cols, thumb = 5, 240
rows = (len(files) + cols - 1) // cols
sheet = Image.new("RGB", (cols * thumb, rows * (thumb + 20)), "white")
draw = ImageDraw.Draw(sheet)

for i, name in enumerate(files):
    img = Image.open(os.path.join(folder, name)).convert("RGB")
    img.thumbnail((thumb, thumb))
    x = (i % cols) * thumb
    y = (i // cols) * (thumb + 20)
    sheet.paste(img, (x, y))
    draw.text((x + 4, y + thumb + 4), name[-24:], fill="black")

sheet.save("preview.jpg")
print("Saved preview.jpg with", len(files), "photos")
