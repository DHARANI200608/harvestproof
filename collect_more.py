import os
from icrawler.builtin import BingImageCrawler, BaiduImageCrawler

SEARCHES = {
    "healthy": [
        "healthy rice field green india",
        "paddy field green aerial view",
        "rice paddy field close up plants",
        "paddy crop growing farmer field",
        "rice field tamil nadu",
        "green paddy field before harvest",
    ],
    "flood": [
        "paddy field flood water submerged",
        "waterlogged rice field",
        "flood affected paddy crop india",
        "rice field flooded after heavy rain",
        "flood damaged rice crop farmers",
        "paddy crop under water",
    ],
    "drought": [
        "paddy field drought cracked soil",
        "rice crop dried drought india",
        "drought affected rice field farmer",
        "paddy crop wilting no water",
        "dry paddy field cracks",
        "rice crop damage drought",
    ],
    "pest": [
        "brown planthopper hopperburn paddy",
        "rice leaf folder damage field",
        "rice stem borer deadheart field",
        "rice blast disease paddy field",
        "pest attack paddy field damage",
        "rice crop insect damage field",
    ],
    "hail": [
        "hailstorm damaged crop field",
        "hail damage rice crop",
        "hail damaged paddy",
        "hailstorm farm crop destroyed",
    ],
}

PER_KEYWORD = 120

for label, keywords in SEARCHES.items():
    folder = os.path.join("dataset", "raw", label)
    os.makedirs(folder, exist_ok=True)
    for kw in keywords:
        for crawler_class in (BingImageCrawler, BaiduImageCrawler):
            print(f"Downloading: {label} -> {kw} ({crawler_class.__name__})")
            try:
                crawler = crawler_class(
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
