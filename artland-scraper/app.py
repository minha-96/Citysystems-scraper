"""Local web UI: scrape product URLs, preview them, push them to Google Sheets.

    python app.py      then open http://127.0.0.1:5000

Only reachable from this computer. credentials.json is read by sheets_sync.py on
the server and is never sent to the browser.
"""
import re
from urllib.parse import urlparse

import requests
from flask import Flask, jsonify, render_template, request

import scraper
import sheets_sync

HOST, PORT = "127.0.0.1", 5000

app = Flask(__name__)
# Refuse other host names, so a website can't reach this app through the browser.
app.config["TRUSTED_HOSTS"] = ["127.0.0.1", "localhost"]

SITE_HOST = urlparse(scraper.BASE_URL).hostname
ALLOWED_HOSTS = {SITE_HOST, SITE_HOST.removeprefix("www.")}


class UserError(Exception):
    """A problem to show in the page."""


@app.errorhandler(UserError)
@app.errorhandler(sheets_sync.SyncError)
def show_error(error):
    return jsonify(error=str(error)), 400


def get_payload():
    # get_json() rejects non-JSON requests, which blocks cross-site form posts.
    payload = request.get_json()
    if not isinstance(payload, dict):
        raise UserError("Invalid request.")
    return payload


def parse_product_url(raw):
    url = str(raw or "").strip()
    if url and not url.startswith("/") and "://" not in url:
        url = "https://" + url
    url = scraper.canonical_product_url(url)
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or parsed.hostname not in ALLOWED_HOSTS:
        raise UserError(f"Only {SITE_HOST} product links are supported.")
    if not parsed.path.startswith("/single-item") or not scraper.sku_from_url(url):
        raise UserError("Not a product link (expected /single-item?sku=...).")
    return url


def find_warnings(product):
    """Warnings as {column, text}, so the page can highlight the right cell."""
    flags = product["review_status"].split(";")
    checks = [
        (not product["price"], "price", "Missing price"),
        (not product["description"], "description", "Blank description"),
        ("PRIVATE_IMAGE_URL" in flags, "image_url", "Private image (login required)"),
        ("BAD_IMAGE_URL" in flags, "image_url", "Missing image"),
        ("NAME_EQUALS_SKU" in flags, "name", "Name is just the SKU"),
    ]
    return [{"column": column, "text": text} for failed, column, text in checks if failed]


@app.get("/")
def index():
    return render_template(
        "index.html", sheet_id=sheets_sync.SHEET_ID, tab_name=sheets_sync.TAB_NAME
    )


@app.post("/api/scrape")
def scrape():
    """Scrape one URL. The page calls this once per URL so it can show progress."""
    url = parse_product_url(get_payload().get("url"))
    try:
        response = scraper.new_session().get(url, timeout=20)
        if response.status_code == 404:
            raise UserError("Product not found on the site.")
        response.raise_for_status()
    except requests.Timeout:
        raise UserError("The site took too long to respond.") from None
    except requests.HTTPError:
        raise UserError(f"The site returned an error ({response.status_code}).") from None
    except requests.RequestException:
        raise UserError("Could not reach the site.") from None
    product = scraper.extract_product(response.text, url, sr_no=1)
    return jsonify(product=product, warnings=find_warnings(product))


@app.post("/api/push")
def push():
    payload = get_payload()
    sheet_id = str(payload.get("sheet_id") or "").strip()
    tab_name = str(payload.get("tab_name") or "").strip()
    link = re.search(r"/spreadsheets/d/([\w-]+)", sheet_id)  # a pasted link works too
    sheet_id = link.group(1) if link else sheet_id
    if not re.fullmatch(r"[\w-]+", sheet_id):
        raise UserError("Enter a valid Google Sheet ID.")
    if not tab_name:
        raise UserError("Enter a tab name.")

    records = payload.get("products")
    if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
        raise UserError("Invalid request.")
    products, skipped, _ = sheets_sync.index_products(
        {column: record.get(column, "") for column in scraper.HEADERS} for record in records
    )
    if not products:
        raise UserError("Nothing to push. Scrape some products first.")

    _, _, cell_updates, counts = sheets_sync.sync_products(products, sheet_id, tab_name)
    return jsonify(**counts, skipped=skipped, cells=len(cell_updates))


if __name__ == "__main__":
    print(f"Open http://{HOST}:{PORT} in your browser (Ctrl+C to stop)")
    app.run(host=HOST, port=PORT)
