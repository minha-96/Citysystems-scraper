from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup

url = "https://www.citysystems.com.sa/products_list?filters=%7B%22category_title%22%3A%22CCTV+Systems%22%2C+%22sub_category_title%22%3A+%22Dash+Cameras%22%7D"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto(url, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)
    html = page.content()
    browser.close()

with open("dash_cameras.html", "w", encoding="utf-8") as f:
    f.write(html)

soup = BeautifulSoup(html, "html.parser")
print("HTML len:", len(html))
print("Text snippet:", repr(" ".join(soup.get_text(" ", strip=True).split())[:500]))
imgs = [img.get("src") for img in soup.find_all("img") if img.get("src") and "/file/" in img.get("src")]
print("Product/file imgs:", len(imgs), imgs[:10])
