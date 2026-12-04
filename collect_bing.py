import os
from icrawler.builtin import BingImageCrawler

SEARCHES = {
    "healthy": [
        "healthy rice field green india",
        "paddy field green aerial view",
        "rice paddy field close up plants",
        "paddy crop growing farmer field",
        "rice field tamil nadu",
        "green paddy field before harvest",
        "paddy field kerala green",
        "rice seedlings field green",
        "paddy field sunrise green",
        "rice field panorama",
    ],
    "flood": [
        "paddy field flood water submerged",
        "waterlogged rice field",
        "flood affected paddy crop india",
        "rice field flooded after heavy rain",
        "flood damaged rice crop farmers",
        "paddy crop under water",
        "flooded farmland crops india",
        "submerged paddy fields cyclone",
        "paddy fields inundated",
        "rice crop damage flood tamil nadu",
    ],
    "drought": [
        "paddy field drought cracked soil",
        "rice crop dried drought india",
        "drought affected rice field farmer",
        "paddy crop wilting no water",
        "dry paddy field cracks",
        "rice crop damage drought",
        "withered paddy crop drought",
        "farmer dry paddy field no rain",
        "drought stricken rice field",
        "dried up paddy field",
    ],
    "pest": [
        "brown planthopper hopperburn paddy",
        "rice leaf folder damage field",
        "rice stem borer deadheart field",
        "rice blast disease paddy field",
        "pest attack paddy field damage",
        "rice crop insect damage field",
        "hopperburn rice field circles",
        "paddy pest infestation farmers",
        "rice field pest damage patches",
        "rice bacterial leaf blight field",
    ],
}

PER_KEYWORD = 100

for label, keywords in SEARCHES.items():
    folder = os.path.join("dataset", "raw", label)
    os.makedirs(folder, exist_ok=True)
    for kw in keywords:
        print(f"Downloading: {label} -> {kw}")
        try:
            crawler = BingImageCrawler(
                storage={"root_dir": folder},
                downloader_threads=4,
            )
            crawler.crawl(
                keyword=kw,
                max_num=PER_KEYWORD,
                file_idx_offset="auto",
            )
        except Exception as e:
            print("Skipped:", e)

print("Download finished.")
