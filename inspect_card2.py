from bs4 import BeautifulSoup

soup = BeautifulSoup(open("dash_cameras.html", encoding="utf-8").read(), "html.parser")
img = soup.find("img", src=lambda s: s and "/file/518f712dda/" in s)

node = img
for level in range(1, 5):
    node = node.find_parent(["div", "li", "article"])
    if not node:
        break
    print(f"=== LEVEL {level} | class={node.get('class')} ===")
    print("TEXT:", " | ".join(t.strip() for t in node.stripped_strings)[:300])
    links = [a.get("href") for a in node.find_all("a", href=True)]
    print("LINKS:", links[:5])
