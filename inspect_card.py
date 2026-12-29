from bs4 import BeautifulSoup

html = open("cctv_rendered.html", encoding="utf-8").read()
soup = BeautifulSoup(html, "html.parser")

for img in soup.find_all("img"):
    src = img.get("src") or ""
    data_src = img.get("data-src") or ""
    if "/file/" in src or "/file/" in data_src:
        parent = img.find_parent(["div", "li", "article"])
        card = parent.find_parent(["div", "li", "article"]) if parent else img
        print("IMG attrs:", img.attrs)
        print("CARD classes:", card.get("class") if card else None)
        print("CARD snippet:\n", card.prettify()[:1200] if card else "")
        print("=" * 60)
        break
