from playwright.sync_api import sync_playwright

url = "https://www.citysystems.com.sa/products_list?filters=%7B%22category_title%22%3A+%22CCTV+Systems%22%7D"

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    page.goto(url, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)

    html = page.content()
    with open("cctv_rendered.html", "w", encoding="utf-8") as f:
        f.write(html)

    links = page.eval_on_selector_all(
        "a[href]",
        "els => els.map(e => ({text: e.innerText.trim(), href: e.href}))"
    )
    interesting = [
        x for x in links
        if x["href"] and "products_list" not in x["href"]
        and not x["href"].startswith(("mailto:", "tel:", "javascript:"))
    ]
    print("Total interesting links:", len(interesting))
    for item in interesting[:20]:
        print(item)

    browser.close()
