import os
from icrawler.builtin import BingImageCrawler

KEYWORDS = [
    "flooded farmland aerial view",
    "flooded crop field india",
    "farm fields submerged flood water",
    "flooded agricultural land crops under water",
    "inundated farmland flood damage crops",
    "waterlogged crop field after heavy rain",
    "flood destroyed crops farmers field",
    "flooded rice paddies aerial",
    "flooded sugarcane field",
    "flooded village farmland india aerial",
]

folder = os.path.join("dataset", "raw", "flood")
os.makedirs(folder, exist_ok=True)

for kw in KEYWORDS:
    print(f"Downloading: flood -> {kw}")
    try:
        crawler = BingImageCrawler(
            storage={"root_dir": folder},
            downloader_threads=4,
        )
        crawler.crawl(keyword=kw, max_num=100, file_idx_offset="auto")
    except Exception as e:
        print("Skipped:", e)

print("Download finished.")
