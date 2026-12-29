import httpx
from bs4 import BeautifulSoup

url = "https://www.citysystems.com.sa/home-page/en"
headers = {"User-Agent": "Mozilla/5.0"}

r = httpx.get(url, headers=headers, follow_redirects=True, timeout=20)
print("Status:", r.status_code)
print("HTML length:", len(r.text))

with open("home.html", "w", encoding="utf-8") as f:
    f.write(r.text)

soup = BeautifulSoup(r.text, "html.parser")
links = [a.get("href") for a in soup.find_all("a", href=True)]
print("Sample links:", links[:15])
