"""Push scraped products from staging.csv to the Google Sheet.

    python sheets_sync.py --dry-run   # show what would change, write nothing
    python sheets_sync.py             # sync

Rows are matched on product URL (SKU if a row has no URL), so re-running updates
existing rows instead of duplicating them. Rows are never deleted, and a blank
scraped value never overwrites a value already in the sheet.

Environment variables (all optional, also read from .env):
    SHEET_ID, TAB_NAME        override the default sheet and tab
    GOOGLE_CREDENTIALS_JSON   service account JSON, used if credentials.json is absent
"""
import argparse
import csv
import json
import os
import sys
from pathlib import Path

import gspread
from dotenv import load_dotenv
from google.auth.exceptions import GoogleAuthError
from gspread.utils import ValueRenderOption, rowcol_to_a1
from requests.exceptions import RequestException

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")  # optional; real environment variables win
CSV_PATH = HERE / "staging.csv"
CREDENTIALS_PATH = HERE / "credentials.json"
SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
SHEET_ID = os.getenv("SHEET_ID", "").strip() or "15QAJ0rbQuKPRzT_8R6t_C5xwelXUZxGLF6SNiWPjukY"
TAB_NAME = os.getenv("TAB_NAME", "").strip() or "sample_products"

# CSV column -> sheet column, where the names differ.
RENAMES = {"name": "product_name", "image_url": "image_urls", "product_url": "source_url"}
# Filled in when blank, but never overwritten: people edit these in the sheet.
HUMAN_COLUMNS = ("review_status", "client_notes")
REQUIRED_HEADERS = ("sr_no", "sku", "product_name", "source_url")


def to_text(value):
    """Comparable text form, so 201.0, 201 and "201.00" in price count as equal."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value if value is not None else "").strip()


def to_cell(column, text):
    """Store plain numeric prices as numbers; everything else stays text."""
    if column == "price":
        try:
            return float(text.replace(",", ""))
        except ValueError:
            pass
    return text


def row_key(row):
    url = to_text(row.get("source_url")).rstrip("/")
    sku = to_text(row.get("sku")).upper()
    return ("url", url) if url else ("sku", sku) if sku else None


class SyncError(Exception):
    """A sync problem with a message that is safe to show to the user."""


def index_products(records):
    """Key scraped records for matching; return (products, skipped, duplicates)."""
    products, skipped, duplicates = {}, 0, 0
    for raw in records:
        product = {RENAMES.get(c, c): to_text(v) for c, v in raw.items() if c}
        key = row_key(product)
        if key is None:
            skipped += 1
            continue
        duplicates += key in products
        products[key] = product  # last one wins
    return products, skipped, duplicates


def load_products(path):
    """Return ({key: product}, CSV columns, skipped count, duplicate count)."""
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        columns = [RENAMES.get(c, c) for c in reader.fieldnames or []]
        products, skipped, duplicates = index_products(reader)
    return products, columns, skipped, duplicates


def plan_sync(values, products):
    """Compare sheet values with products; return (new_rows, cell_updates, counts)."""
    headers = [to_text(h) for h in values[0]] if values else []
    missing = [h for h in REQUIRED_HEADERS if h not in headers]
    if missing:
        raise SyncError(f"The tab is missing header(s): {', '.join(missing)}")

    existing, last_sr_no = {}, 0
    for row_number, values_row in enumerate(values[1:], start=2):
        row = dict(zip(headers, values_row))
        key = row_key(row)
        if key is not None:
            existing.setdefault(key, (row_number, row))
        sr_no = to_text(row.get("sr_no"))
        if sr_no.isdecimal():
            last_sr_no = max(last_sr_no, int(sr_no))

    new_rows, cell_updates = [], []
    counts = {"added": 0, "updated": 0, "unchanged": 0}
    for key, product in products.items():
        if key not in existing:
            last_sr_no += 1  # continue the sheet's numbering, not the CSV's
            new_rows.append([
                last_sr_no if h == "sr_no" else to_cell(h, product.get(h, ""))
                for h in headers
            ])
            counts["added"] += 1
            continue

        row_number, row = existing[key]
        changes = []
        for col, header in enumerate(headers, start=1):
            new = product.get(header, "")
            if header == "sr_no" or not new:
                continue
            if header in HUMAN_COLUMNS and to_text(row.get(header)):
                continue
            cell = to_cell(header, new)
            current = to_cell(header, to_text(row.get(header)))
            if to_text(cell) != to_text(current):
                changes.append({"range": rowcol_to_a1(row_number, col), "values": [[cell]]})
        cell_updates.extend(changes)
        counts["updated" if changes else "unchanged"] += 1
    return new_rows, cell_updates, counts


def apply_sync(worksheet, row_count, new_rows, cell_updates):
    """Write everything in one request."""
    data = list(cell_updates)
    if new_rows:
        last_row = row_count + len(new_rows)
        if last_row > worksheet.row_count:
            worksheet.add_rows(last_row - worksheet.row_count)
        data.append({"range": f"A{row_count + 1}", "values": new_rows})
    if data:
        # RAW: scraped text is never interpreted as a formula or a date.
        worksheet.batch_update(data, raw=True)


def get_client():
    """Sign in with credentials.json, or GOOGLE_CREDENTIALS_JSON if there is no file."""
    if CREDENTIALS_PATH.exists():
        source, text = "credentials.json", CREDENTIALS_PATH.read_text(encoding="utf-8")
    else:
        source, text = "GOOGLE_CREDENTIALS_JSON", os.getenv("GOOGLE_CREDENTIALS_JSON", "")
    if not text.strip():
        raise SyncError("No Google credentials. Add credentials.json next to sheets_sync.py "
                        "or set GOOGLE_CREDENTIALS_JSON.")
    try:
        return gspread.service_account_from_dict(json.loads(text), scopes=SCOPES)
    except (ValueError, TypeError, AttributeError, GoogleAuthError):
        # "from None" keeps the key out of tracebacks and logs.
        raise SyncError(f"{source} is not a valid service account key.") from None


def sync_products(products, sheet_id=SHEET_ID, tab_name=TAB_NAME, dry_run=False):
    """Sync products to a tab; return (headers, new_rows, cell_updates, counts)."""
    client = get_client()
    try:
        worksheet = client.open_by_key(sheet_id).worksheet(tab_name)
        values = worksheet.get_all_values(value_render_option=ValueRenderOption.unformatted)
        new_rows, cell_updates, counts = plan_sync(values, products)
        if not dry_run:
            apply_sync(worksheet, len(values), new_rows, cell_updates)
    except gspread.WorksheetNotFound:
        raise SyncError(f"Tab '{tab_name}' not found in the sheet.") from None
    except (gspread.SpreadsheetNotFound, PermissionError):
        raise SyncError("Cannot open the sheet. Check the ID, and share the sheet (Editor) "
                        "with the service account's client_email.") from None
    except gspread.exceptions.APIError as error:
        raise SyncError(f"Google Sheets error: {error}") from error
    except (GoogleAuthError, RequestException) as error:
        raise SyncError("Could not reach or sign in to Google. Check your internet "
                        "connection and the service account key.") from error
    return [to_text(h) for h in values[0]], new_rows, cell_updates, counts


def print_preview(headers, new_rows, cell_updates):
    for row in new_rows:
        print(f"\n+ NEW ROW {row[headers.index('sku')]}")
        for header, cell in zip(headers, row):
            text = to_text(cell).replace("\n", "\n" + " " * 16)
            print(f"  {header:<13} {text or '(blank)'}")
    for update in cell_updates:
        print(f"\n~ UPDATE {update['range']}: {update['values'][0][0]}")
    print()


def main():
    parser = argparse.ArgumentParser(description="Sync staging.csv to Google Sheets.")
    parser.add_argument("--dry-run", action="store_true", help="show changes without writing")
    args = parser.parse_args()

    if not CSV_PATH.exists():
        sys.exit(f"Error: file not found: {CSV_PATH}")

    products, csv_columns, skipped, duplicates = load_products(CSV_PATH)
    try:
        headers, new_rows, cell_updates, counts = sync_products(products, dry_run=args.dry_run)
    except SyncError as error:
        sys.exit(f"Error: {error}")

    if args.dry_run:
        # Windows consoles may not be able to print every scraped character.
        sys.stdout.reconfigure(errors="replace")
        print_preview(headers, new_rows, cell_updates)
    print("DRY RUN - nothing was written" if args.dry_run else "Sync complete")
    print(f"  Added:     {counts['added']}")
    print(f"  Updated:   {counts['updated']} ({len(cell_updates)} cells)")
    print(f"  Unchanged: {counts['unchanged']}")
    print(f"  Skipped:   {skipped} (no URL or SKU)")
    if duplicates:
        print(f"  Duplicate CSV rows merged: {duplicates}")
    private = [p for p in products.values() if "/private/files/" in p.get("image_urls", "")]
    if private:
        print(f"  Images NOT public (login required): {len(private)}")
        for product in private:
            print(f"    {product['sku']}: {product['image_urls']}")
    not_synced = [c for c in csv_columns if c not in headers]
    if not_synced:
        print(f"  CSV columns not in the sheet: {', '.join(not_synced)}")
    not_filled = [h for h in headers if h and h not in csv_columns]
    if not_filled:
        print(f"  Sheet columns not in the CSV (left as is): {', '.join(not_filled)}")


if __name__ == "__main__":
    main()
