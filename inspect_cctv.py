import re
from bs4 import BeautifulSoup

html = open("cctv.html", encoding="utf-8").read()
soup = BeautifulSoup(html, "html.parser")

print("Title:", soup.title.string.strip() if soup.title and soup.title.string else None)
print("Scripts:", len(soup.find_all("script")))
print("Images:", len(soup.find_all("img")))

# Check for embedded JSON or API endpoints
for pat in [r"https?://[^\s\"'<>]+api[^\s\"'<>]*", r"__NEXT_DATA__", r"application/ld\+json", r"sku", r"price"]:
    hits = re.findall(pat, html, re.I)
    print(f"Pattern {pat}: {len(hits)} hits", hits[:3])

# Sample non-products_list links
other_links = []
for a in soup.find_all("a", href=True):
    h = a["href"]
    if "products_list" not in h and not h.startswith(("javascript:", "#")):
        other_links.append((a.get_text(" ", strip=True)[:40], h))
print("Other links sample:", dict.fromkeys(other_links))
