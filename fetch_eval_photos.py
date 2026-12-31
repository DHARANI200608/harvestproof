"""Download free-licensed real crop photos from Wikimedia Commons into eval_data/genuine/.

Saves license and source URL for every downloaded image into eval_data/sources.csv.
Also copies the 5 real user-uploaded photos from uploads/claim_4/ (skips synthetic claim_1..3).
"""

import csv
import shutil
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
GENUINE_DIR = ROOT / "eval_data" / "genuine"
SOURCES_CSV = ROOT / "eval_data" / "sources.csv"

API_URL = "https://commons.wikimedia.org/w/api.php"
HEADERS = {"User-Agent": "HarvestProofAcademicProject/1.0 (https://github.com/harvestproof; educational)"}

# Search queries targeting real free-licensed rice/paddy flood, drought, and healthy crop photos.
QUERIES = [
    ("flood", "flooded rice field"),
    ("flood", "agricultural field flood"),
    ("flood", "flooded farm crop"),
    ("drought", "cracked soil drought"),
    ("drought", "dry cracked earth farm"),
    ("healthy", "rice paddy field India"),
    ("healthy", "paddy field Tamil Nadu"),
]

ALLOWED_LICENSES = ("cc0", "cc by", "cc-by", "public domain", "pd")


def is_free_license(license_name: str) -> bool:
    low = (license_name or "").lower()
    return any(tok in low for tok in ALLOWED_LICENSES) and "nc" not in low


def collect_existing_real_uploads(rows: list[dict]) -> int:
    """Copy non-synthetic photos from uploads/claim_4 into eval_data/genuine."""
    GENUINE_DIR.mkdir(parents=True, exist_ok=True)
    claim4_dir = ROOT / "uploads" / "claim_4"
    count = 0
    if claim4_dir.is_dir():
        for src in sorted(claim4_dir.glob("*.jpg")):
            if "overlay" in src.name:
                continue
            dst_name = f"drought_upload_claim4_{src.name}"
            dst = GENUINE_DIR / dst_name
            if not dst.exists():
                shutil.copy2(src, dst)
            rows.append(
                {
                    "filename": dst_name,
                    "category": "drought",
                    "license": "User-supplied (already in uploads/claim_4)",
                    "source_url": str(src.relative_to(ROOT)),
                }
            )
            count += 1
    return count


def search_and_download(category: str, query: str, target_count: int, rows: list[dict], existing_urls: set[str], start_idx: int = 1) -> int:
    """Query Wikimedia Commons API for free-licensed JPEG images and save them locally."""
    params = {
        "action": "query",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
        "gsrnamespace": 6,
        "gsrlimit": 25,
        "prop": "imageinfo",
        "iiprop": "url|mime|size|extmetadata",
        "iiurlwidth": 800,
        "format": "json",
    }
    resp = requests.get(API_URL, params=params, headers=HEADERS, timeout=20)
    resp.raise_for_status()
    pages = resp.json().get("query", {}).get("pages", {})
    downloaded = 0

    for _, page in sorted(pages.items(), key=lambda item: item[0]):
        if downloaded >= target_count:
            break
        info_list = page.get("imageinfo") or []
        if not info_list:
            continue
        info = info_list[0]
        mime = info.get("mime", "")
        if mime not in ("image/jpeg", "image/png"):
            continue
        width = int(info.get("width") or 0)
        height = int(info.get("height") or 0)
        if width < 400 or height < 300:
            continue

        ext = info.get("extmetadata") or {}
        lic_short = (ext.get("LicenseShortName") or {}).get("value", "")
        if not is_free_license(lic_short):
            continue

        page_url = info.get("descriptionurl") or info.get("url") or ""
        if not page_url or page_url in existing_urls:
            continue

        img_url = info.get("thumburl") or info.get("url")
        if not img_url:
            continue

        ext_suffix = ".jpg" if mime == "image/jpeg" else ".png"
        fname = f"{category}_commons_{start_idx + downloaded:02d}{ext_suffix}"
        dst = GENUINE_DIR / fname
        try:
            r_img = requests.get(img_url, headers=HEADERS, timeout=20)
            r_img.raise_for_status()
            if len(r_img.content) < 10_000:
                continue
            dst.write_bytes(r_img.content)
        except Exception:
            continue

        existing_urls.add(page_url)
        rows.append(
            {
                "filename": fname,
                "category": category,
                "license": lic_short,
                "source_url": page_url,
            }
        )
        downloaded += 1
        print(f"[DL] {fname} ({lic_short})")

    return downloaded


def main() -> None:
    GENUINE_DIR.mkdir(parents=True, exist_ok=True)
    # Remove any old commons files from partial earlier run so numbering is clean
    for old in GENUINE_DIR.glob("*_commons_*"):
        if old.is_file():
            old.unlink()

    rows: list[dict] = []
    existing_urls: set[str] = set()

    n_uploads = collect_existing_real_uploads(rows)
    print(f"[UPLOADS] Copied {n_uploads} real photo(s) from uploads/claim_4 (skipped synthetic claim_1..3).")

    # Target: 25 genuine total (5 uploaded drought + up to 9 flood + 4 drought + 7 healthy)
    remaining = {"flood": 9, "drought": 4, "healthy": 7}
    cat_idx = {"flood": 1, "drought": 1, "healthy": 1}
    for cat, q in QUERIES:
        if remaining[cat] <= 0:
            continue
        try:
            n = search_and_download(cat, q, remaining[cat], rows, existing_urls, start_idx=cat_idx[cat])
            remaining[cat] -= n
            cat_idx[cat] += n
            print(f"[COMMONS] {cat} ('{q}'): downloaded {n} (still need {remaining[cat]})")
        except Exception as exc:
            print(f"[COMMONS WARN] {cat} query '{q}' failed: {type(exc).__name__}: {exc}")

    with SOURCES_CSV.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["filename", "category", "license", "source_url"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"[DONE] Total genuine photos cataloged in {SOURCES_CSV}: {len(rows)}")


if __name__ == "__main__":
    main()
