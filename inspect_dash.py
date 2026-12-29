from bs4 import BeautifulSoup

soup = BeautifulSoup(open("dash_cameras.html", encoding="utf-8").read(), "html.parser")
for img in soup.find_all("img"):
    src = img.get("src") or ""
    if "/file/" in src:
        card = img.find_parent(["div", "li", "article"])
        if card:
            text = " | ".join(t.strip() for t in card.stripped_strings)
            print("IMG:", src)
            print("TEXT:", text[:250])
            print("-" * 50)
