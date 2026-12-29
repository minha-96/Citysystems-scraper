from bs4 import BeautifulSoup

html = open("cctv_rendered.html", encoding="utf-8").read()
soup = BeautifulSoup(html, "html.parser")

print("=== /file/ imgs ===")
for img in soup.find_all("img"):
    src = img.get("src") or img.get("data-src") or ""
    if "/file/" in src:
        print(img.get("width"), src)

print("\n=== elements with data-product / onclick / item ===")
for el in soup.find_all(True):
    attrs = " ".join(f"{k}={v}" for k, v in el.attrs.items())
    if any(k in attrs.lower() for k in ["onclick", "product_id", "item_id", "sku", "add-to-cart"]):
        txt = " ".join(el.get_text(" ", strip=True).split())[:100]
        print(el.name, el.get("class"), "|", txt)
        break
