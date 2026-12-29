import csv
from urllib.parse import urljoin
from bs4 import BeautifulSoup

base = "https://www.citysystems.com.sa"
soup = BeautifulSoup(open("dash_cameras.html", encoding="utf-8").read(), "html.parser")

rows = []
for i, card in enumerate(soup.select("div.list-product"), start=1):
    link = card.find("a", href=lambda h: h and "/single-item" in h)
    product_url = urljoin(base, link["href"]) if link else ""
    sku = product_url.split("sku=")[-1] if "sku=" in product_url else ""

    img = card.find("img")
    img_src = img.get("src") or img.get("data-src") or "" if img else ""
    image_url = urljoin(base, img_src) if img_src else ""

    parts = [t.strip() for t in card.stripped_strings if t.strip().lower() != "login"]
    name = parts[1] if len(parts) > 1 else (parts[0] if parts else "")
    description = " | ".join(parts)

    rows.append({
        "sr_no": i,
        "sku": sku or (parts[0] if parts else ""),
        "name": name,
        "category": "CCTV Systems",
        "subcategory": "Dash Cameras",
        "price": "",
        "image_url": image_url,
        "product_url": product_url,
        "description": description,
    })

with open("dash_cameras.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=[
            "sr_no", "sku", "name", "category", "subcategory",
            "price", "image_url", "product_url", "description"
        ],
    )
    writer.writeheader()
    writer.writerows(rows)

print("Saved rows:", len(rows))
for r in rows[:3]:
    print(r["sr_no"], "|", r["sku"], "|", r["name"][:60])
