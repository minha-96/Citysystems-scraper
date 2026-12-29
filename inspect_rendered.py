from bs4 import BeautifulSoup

html = open("cctv_rendered.html", encoding="utf-8").read()
soup = BeautifulSoup(html, "html.parser")

print("iframes:", len(soup.find_all("iframe")))
imgs = [img.get("src") for img in soup.find_all("img") if img.get("src")]
print("imgs:", len(imgs))
for u in imgs[:15]:
    print(" ", u)

for kw in ["product", "card", "item", "price", "sku", "cctv"]:
    matches = [el.name for el in soup.find_all(attrs={"class": lambda c: c and kw in " ".join(c).lower()})]
    print(f"class~={kw}: {len(matches)}")
