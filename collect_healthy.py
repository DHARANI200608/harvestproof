import os
from icrawler.builtin import BingImageCrawler

KEYWORDS = [
    "green paddy field landscape",
    "paddy field green aerial view india",
    "rice field green plants farm landscape",
    "green rice paddies terraces",
    "paddy field tamil nadu green farm",
    "rice farm green crop wide shot",
    "young paddy crop green field water",
    "paddy field before harvest green",
    "banana plantation green farm india",
    "green farmland crops india landscape",
]

folder = os.path.join("dataset", "raw", "healthy")
os.makedirs(folder, exist_ok=True)

for kw in KEYWORDS:
    print(f"Downloading: healthy -> {kw}")
    try:
        crawler = BingImageCrawler(
            storage={"root_dir": folder},
            downloader_threads=4,
        )
        crawler.crawl(keyword=kw, max_num=100, file_idx_offset="auto")
    except Exception as e:
        print("Skipped:", e)

print("Download finished.")
