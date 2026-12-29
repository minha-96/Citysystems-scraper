from playwright.sync_api import sync_playwright

url = "https://www.citysystems.com.sa/products_list?filters=%7B%22category_title%22%3A+%22CCTV+Systems%22%7D"
api_calls = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()

    def on_response(resp):
        ct = resp.headers.get("content-type", "")
        if "json" in ct or "api" in resp.url.lower():
            api_calls.append((resp.status, ct, resp.url))

    page.on("response", on_response)
    page.goto(url, wait_until="networkidle", timeout=60000)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(4000)

    body_text = page.inner_text("body")
    print("Body text length:", len(body_text))
    print("Body snippet:", repr(body_text[:400]))
    print("JSON/API responses:", len(api_calls))
    for item in api_calls[:20]:
        print(" ", item)

    browser.close()
