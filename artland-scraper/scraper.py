import csv
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.citysystems.com.sa"

HEADERS = [
    "sr_no",
    "sku",
    "name",
    "category",
    "subcategory",
    "price",
    "image_url",
    "product_url",
    "description",
    "review_status",
    "client_notes",
]


def normalize_url(raw_url: Optional[str]) -> str:
    if not raw_url:
        return ""
    cleaned = raw_url.strip()
    if not cleaned or cleaned.lower().endswith("/none"):
        return urljoin(BASE_URL, cleaned) if cleaned else ""
    return urljoin(BASE_URL, cleaned)


def sku_from_url(url: str) -> str:
    return clean_text(parse_qs(urlparse(url).query).get("sku", [""])[0])


def canonical_product_url(url: str) -> str:
    """
    One URL per product: /single-item/en?sku=X and /single-item/ar?sku=X both
    become /single-item?sku=X, the form used to match rows in the sheet.
    """
    full_url = normalize_url(url)
    sku = sku_from_url(full_url)
    parsed = urlparse(full_url)
    same_site = (parsed.hostname or "").removeprefix("www.") == urlparse(BASE_URL).hostname.removeprefix("www.")
    if not sku or not same_site or not parsed.path.startswith("/single-item"):
        return full_url
    return f"{BASE_URL}/single-item?sku={quote(sku, safe='/(),')}"


def classify_image_url(image_url: str) -> Tuple[str, Optional[str]]:
    """
    Returns (normalized_image_url, flag_or_none).
    Keeps /private/files/... URLs intact and flags them as PRIVATE_IMAGE_URL.
    """
    if not image_url:
        return "", "BAD_IMAGE_URL"

    parsed = urlparse(image_url)
    path = (parsed.path or "").lower()

    if "/private/files/" in path:
        return image_url, "PRIVATE_IMAGE_URL"

    if path.endswith("/none") or parsed.scheme not in ("http", "https"):
        return image_url, "BAD_IMAGE_URL"

    return image_url, None


def clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def load_urls(urls_file: Path) -> List[str]:
    if not urls_file.exists():
        raise FileNotFoundError(f"URL list not found: {urls_file}")

    seen = set()
    urls: List[str] = []
    for line in urls_file.read_text(encoding="utf-8").splitlines():
        item = line.strip()
        if not item or item.startswith("#"):
            continue
        full_url = canonical_product_url(item)
        if full_url not in seen:
            seen.add(full_url)
            urls.append(full_url)
    return urls


def load_done_urls(checkpoint_path: Path) -> set:
    if not checkpoint_path.exists():
        return set()
    return {
        line.strip()
        for line in checkpoint_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def append_checkpoint(checkpoint_path: Path, product_url: str) -> None:
    with checkpoint_path.open("a", encoding="utf-8") as f:
        f.write(product_url + "\n")


def extract_description(soup: BeautifulSoup) -> str:
    """
    Text of the page's "Description" tab, one line per heading or bullet.
    Returns "" when the site has no description, never other page text.
    """
    panel = soup.select_one("#des-details1 .product-description-wrapper")
    if not panel:
        return ""

    # Mark block edges so bullets don't run together once whitespace is collapsed.
    mark = "\x1e"
    for br in panel.find_all("br"):
        br.replace_with(mark)
    for block in panel.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "div", "tr"]):
        block.insert(0, mark)
        block.append(mark)
    lines = (clean_text(part) for part in panel.get_text().split(mark))
    return "\n".join(line for line in lines if line)


def new_session() -> requests.Session:
    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (ArtlandCatalogSync/1.0)"})
    return session


def extract_product(html: str, product_url: str, sr_no: int) -> Dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")

    sku = clean_text(
        (soup.select_one("[data-sku]") or {}).get("data-sku")
        if soup.select_one("[data-sku]")
        else sku_from_url(product_url) or product_url
    )
    name_el = soup.select_one(".product-details-content h2")
    name = clean_text(name_el.get_text() if name_el else "") or sku
    price_el = soup.select_one(".price, [itemprop='price']")
    price = clean_text(price_el.get_text() if price_el else "")

    img_el = soup.select_one(".product-details-img img")
    raw_img = img_el.get("src") if img_el else ""
    image_url, img_flag = classify_image_url(normalize_url(raw_img))

    category = "CCTV Systems"
    subcategory = ""
    description = extract_description(soup)

    flags: List[str] = []
    if img_flag:
        flags.append(img_flag)
    if sku and name and name.strip().lower() == sku.strip().lower():
        flags.append("NAME_EQUALS_SKU")
    if not price:
        flags.append("MISSING_PRICE")

    return {
        "sr_no": str(sr_no),
        "sku": sku,
        "name": name,
        "category": category,
        "subcategory": subcategory,
        "price": price,
        "image_url": image_url,
        "product_url": product_url,
        "description": description,
        "review_status": ";".join(flags),
        "client_notes": "",
    }


def write_staging_csv(records: List[Dict[str, str]], output_csv: Path) -> None:
    with output_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=HEADERS)
        writer.writeheader()
        writer.writerows(records)


def run_batch(
    urls_file: Path = Path("urls.txt"),
    output_csv: Path = Path("staging.csv"),
    checkpoint_file: Path = Path("scraped_urls.log"),
    delay_sec: float = 0.6,
) -> None:
    urls = load_urls(urls_file)
    done = load_done_urls(checkpoint_file)
    records: List[Dict[str, str]] = []

    session = new_session()

    for idx, url in enumerate(urls, start=1):
        if url in done:
            continue
        resp = session.get(url, timeout=20)
        resp.raise_for_status()
        rec = extract_product(resp.text, url, sr_no=idx)
        records.append(rec)
        append_checkpoint(checkpoint_file, url)
        time.sleep(delay_sec)

    write_staging_csv(records, output_csv)

    print(f"Scraped {len(records)} new URLs -> {output_csv}")


if __name__ == "__main__":
    run_batch()