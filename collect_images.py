import os
from icrawler.builtin import BingImageCrawler

# class name -> search keywords
SEARCHES = {
    "healthy": [
        "healthy paddy field green",
        "rice crop field growing india",
        "paddy field tamil nadu green",
    ],
    "flood": [
        "flooded paddy field",
        "rice field flood damage",
        "submerged rice crop flood",
    ],
    "drought": [
        "drought paddy field cracked soil",
        "drought damaged rice crop",
        "dry rice field drought",
    ],
    "pest": [
        "brown planthopper hopperburn rice field",
        "rice stem borer damage field",
        "paddy pest damage field",
    ],
    "hail": [
        "hail damage rice crop",
        "hailstorm damaged paddy field",
    ],
}

IMAGES_PER_KEYWORD = 60

for label, keywords in SEARCHES.items():
    folder = os.path.join("dataset", "raw", label)
    os.makedirs(folder, exist_ok=True)
    for kw in keywords:
        print(f"Downloading: {label} -> {kw}")
        crawler = BingImageCrawler(
            storage={"root_dir": folder},
            downloader_threads=4,
        )
        crawler.crawl(
            keyword=kw,
            max_num=IMAGES_PER_KEYWORD,
            file_idx_offset="auto",
        )

print("Download finished.")
