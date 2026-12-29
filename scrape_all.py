import csv
import json
import time
from urllib.parse import urljoin, urlparse, parse_qs
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

base = "https://www.citysystems.com.sa"
home_soup = BeautifulSoup(open("home.html", encoding="utf-8").read(), "html.parser")

# Step 1: Collect top-level category URLs from home.html
top_cats = {}
for a in home_soup.find_all("a", href=True):
    href = a["href"]
    if "/products_list" in href:
        full = urljoin(base, href)
        top_cats[full] = a.get_text(" ", strip=True) or "Category"

print("Top-level categories found:", len(top_cats))

seen_skus = set()
rows = []
subcat_urls = {}

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    # Step 2: Visit each top-level category to discover subcategory URLs (and any direct products)
    for idx, (cat_url, cat_label) in enumerate(top_cats.items(), start=1):
        try:
            page.goto(cat_url, wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(1500)
            soup = BeautifulSoup(page.content(), "html.parser")

            # Check for subcategory links inside data-url or nav-icon
            found_subs = 0
            for el in soup.select("[data-url], nav.nav-icon a[href*='products_list']"):
                href = el.get("data-url") or el.get("href")
                if href and "sub_category_title" in href:
                    full = urljoin(base, href)
                    if full not in subcat_urls:
                        subcat_urls[full] = el.get("data-handler") or el.get_text(" ", strip=True) or "Subcategory"
                        found_subs += 1

            print(f"[Cat {idx}/{len(top_cats)}] {cat_label} -> {found_subs} new subcategories")
            time.sleep(0.5)
        except Exception as e:
            print(f"[Cat {idx}/{len(top_cats)}] ERROR {cat_label}: {e}")

    print("\nTotal subcategory URLs discovered:", len(subcat_urls))
    print("Now scraping products from each subcategory...\n")

    # Step 3: Scrape div.list-product cards from every subcategory URL
    for idx, (url, label) in enumerate(subcat_urls.items(), start=1):
        try:
            page.goto(url, wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(2000)
            soup = BeautifulSoup(page.content(), "html.parser")

            cat, subcat = "", label
            qs = parse_qs(urlparse(url).query)
            if "filters" in qs:
                try:
                    f = json.loads(qs["filters"][0])
                    cat = f.get("category_title", cat).strip()
                    subcat = f.get("sub_category_title", subcat).strip()
                except Exception:
                    pass

            cards = soup.select("div.list-product")
            added = 0
            for card in cards:
                link = card.find("a", href=lambda h: h and "/single-item" in h)
                prod_url = urljoin(base, link["href"]) if link else ""
                sku = prod_url.split("sku=")[-1] if "sku=" in prod_url else ""

                img = card.find("img")
                img_src = (img.get("src") or img.get("data-src") or "") if img else ""
                img_url = urljoin(base, img_src) if img_src else ""

                parts = [t.strip() for t in card.stripped_strings if t.strip().lower() != "login"]
                name = parts[1] if len(parts) > 1 else (parts[0] if parts else "")
                desc = " | ".join(parts)

                key = sku or prod_url or name
                if not key or key in seen_skus:
                    continue
                seen_skus.add(key)
                added += 1

                rows.append({
                    "sr_no": len(rows) + 1,
                    "sku": sku or (parts[0] if parts else ""),
                    "name": name,
                    "category": cat,
                    "subcategory": subcat,
                    "price": "",
                    "image_url": img_url,
                    "product_url": prod_url,
                    "description": desc,
                })

            print(f"[{idx}/{len(subcat_urls)}] {cat} / {subcat} -> {len(cards)} cards, +{added} new (total: {len(rows)})")
            time.sleep(0.5)
        except Exception as e:
            print(f"[{idx}/{len(subcat_urls)}] ERROR {url}: {e}")

    browser.close()

with open("all_products.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=[
            "sr_no", "sku", "name", "category", "subcategory",
            "price", "image_url", "product_url", "description"
        ],
    )
    writer.writeheader()
    writer.writerows(rows)

print("\nDone. Total unique products:", len(rows))
