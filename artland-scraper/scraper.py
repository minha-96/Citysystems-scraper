import csv
import json
import os
import re
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

load_dotenv()

SHEET_ID = os.getenv("GOOGLE_SHEET_ID", "").strip()
SA_JSON_PATH = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
STAGING_TAB = os.getenv("GOOGLE_STAGING_TAB", "staging").strip()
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
        full_url = normalize_url(item)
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


def extract_product(html: str, product_url: str, sr_no: int) -> Dict[str, str]:
    soup = BeautifulSoup(html, "html.parser")

    sku = clean_text(
        (soup.select_one("[data-sku]") or {}).get("data-sku")
        if soup.select_one("[data-sku]")
        else re.sub(r".*[?&]sku=", "", product_url)
    )
    name = clean_text(soup.select_one("h1").get_text() if soup.select_one("h1") else sku)
    price_el = soup.select_one(".price, [itemprop='price']")
    price = clean_text(price_el.get_text() if price_el else "")

    img_el = soup.select_one("img.product-image, .product-gallery img, main img")
    raw_img = img_el.get("src") if img_el else ""
    image_url, img_flag = classify_image_url(normalize_url(raw_img))

    category = "CCTV Systems"
    subcategory = ""
    desc_el = soup.select_one(".description, [itemprop='description']")
    description = clean_text(desc_el.get_text() if desc_el else f"{sku} | {name}")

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


def get_sheets_service():
    if not SHEET_ID or not SA_JSON_PATH:
        raise RuntimeError("Set GOOGLE_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON in .env")
    creds = Credentials.from_service_account_file(
        SA_JSON_PATH,
        scopes=["https://www.googleapis.com/auth/spreadsheets"],
    )
    return build("sheets", "v4", credentials=creds)


def ensure_tab_exists(service, tab_name: str) -> None:
    meta = service.spreadsheets().get(spreadsheetId=SHEET_ID).execute()
    existing = {s["properties"]["title"] for s in meta.get("sheets", [])}
    if tab_name not in existing:
        service.spreadsheets().batchUpdate(
            spreadsheetId=SHEET_ID,
            body={"requests": [{"addSheet": {"properties": {"title": tab_name}}}]},
        ).execute()


def push_staging(records: List[Dict[str, str]]) -> None:
    service = get_sheets_service()
    ensure_tab_exists(service, STAGING_TAB)

    existing_resp = (
        service.spreadsheets()
        .values()
        .get(spreadsheetId=SHEET_ID, range=f"{STAGING_TAB}!A1:K")
        .execute()
    )
    existing_rows = existing_resp.get("values", [])

    # Preserve existing human review_status and client_notes keyed by product_url
    preserved: Dict[str, Tuple[str, str]] = {}
    for row in existing_rows[1:]:
        url_key = row[7].strip() if len(row) > 7 else ""
        if url_key:
            rev = row[9] if len(row) > 9 else ""
            notes = row[10] if len(row) > 10 else ""
            if rev or notes:
                preserved[url_key] = (rev, notes)

    merged_rows: List[List[str]] = [HEADERS]
    for rec in records:
        url_key = rec["product_url"].strip()
        if url_key in preserved:
            rev, notes = preserved[url_key]
            if rev:
                rec["review_status"] = rev
            if notes:
                rec["client_notes"] = notes
        merged_rows.append([rec.get(col, "") for col in HEADERS])

    service.spreadsheets().values().update(
        spreadsheetId=SHEET_ID,
        range=f"{STAGING_TAB}!A1",
        valueInputOption="USER_ENTERED",
        body={"values": merged_rows},
    ).execute()


def run_batch(
    urls_file: Path = Path("urls.txt"),
    output_csv: Path = Path("staging.csv"),
    checkpoint_file: Path = Path("scraped_urls.log"),
    delay_sec: float = 0.6,
    sync_sheets: bool = False,
) -> None:
    urls = load_urls(urls_file)
    done = load_done_urls(checkpoint_file)
    records: List[Dict[str, str]] = []

    session = requests.Session()
    session.headers.update({"User-Agent": "Mozilla/5.0 (ArtlandCatalogSync/1.0)"})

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
    if sync_sheets:
        push_staging(records)

    print(f"Scraped {len(records)} new URLs -> {output_csv}")


if __name__ == "__main__":
    run_batch(sync_sheets=os.getenv("SYNC_SHEETS", "false").lower() == "true")