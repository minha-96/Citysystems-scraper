import httpx
from bs4 import BeautifulSoup
from urllib.parse import urljoin

base = "https://www.citysystems.com.sa"
url = base + "/products_list?filters=%7B%22category_title%22%3A+%22CCTV+Systems%22%7D"
headers = {"User-Agent": "Mozilla/5.0"}

r = httpx.get(url, headers=headers, follow_redirects=True, timeout=20)
print("Status:", r.status_code, "Len:", len(r.text))

with open("cctv.html", "w", encoding="utf-8") as f:
    f.write(r.text)

soup = BeautifulSoup(r.text, "html.parser")
hrefs = [urljoin(base, a["href"]) for a in soup.find_all("a", href=True)]
prod_like = [u for u in dict.fromkeys(hrefs) if "product" in u.lower() or "item" in u.lower() or "detail" in u.lower()]
print("Candidate links:", len(prod_like))
for u in prod_like[:15]:
    print(" ", u)
