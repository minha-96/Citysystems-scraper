import json
import os
from anthropic import Anthropic
from bs4 import BeautifulSoup

soup = BeautifulSoup(open("dash_cameras.html", encoding="utf-8").read(), "html.parser")

# Keep only the main content area to save tokens
for tag in soup(["script", "style", "svg", "noscript", "header", "footer"]):
    tag.decompose()

compact_html = " ".join(str(soup).split())[:60000]

client = Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"])
resp = client.messages.create(
    model="claude-sonnet-4-5",
    max_tokens=4096,
    messages=[
        {
            "role": "user",
            "content": (
                "Extract all products from this HTML into a JSON array. "
                "Each item must have keys: sku, name, category, subcategory, price, currency, image_url, description. "
                "Prefix relative /file/ image URLs with https://www.citysystems.com.sa. "
                "Return ONLY valid JSON.\n\n"
                + compact_html
            ),
        }
    ],
)

text = resp.content[0].text.strip()
if text.startswith("```"):
    text = text.split("\n", 1)[1].rsplit("```", 1)[0].strip()

items = json.loads(text)
with open("products.json", "w", encoding="utf-8") as f:
    json.dump(items, f, indent=2, ensure_ascii=False)

print("Extracted products:", len(items))
print(json.dumps(items[:2], indent=2, ensure_ascii=False))
