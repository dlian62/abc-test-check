import json
import os
import re
import urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright

HOME_URL = "https://www.abcbullion.com"
STATE_FILE = Path("last_price.json")
PCT_THRESHOLD = 0.0075  # 0.75% increase over the previous spot price
NTFY_TOPIC = os.environ["NTFY_TOPIC"]


def fetch_gold_aud(url: str) -> float:
    api_hits: list[tuple[str, str]] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            locale="en-AU",
            timezone_id="Australia/Sydney",
            viewport={"width": 1366, "height": 900},
        )
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )
        page = context.new_page()

        def handle_response(resp):
            try:
                ct = resp.headers.get("content-type", "")
                if "json" in ct or any(k in resp.url.lower() for k in ("price", "spot", "ticker", "metal")):
                    body = resp.text()
                    if any(k in body.lower() for k in ("gold", "aud", "xau")):
                        api_hits.append((resp.url, body[:1500]))
            except Exception:
                pass

        page.on("response", handle_response)
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_timeout(8000)

        title = page.title()
        body_text = page.inner_text("body")
        browser.close()

    # Check if currency defaulted to USD and switch or parse accordingly
    # Look for "Buy Gold" followed by any whitespace/newlines and a decimal number
    match = re.search(
        r"Buy\s+Gold[\s\S]{0,40}?\$?\s*([0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2})",
        body_text,
        re.IGNORECASE,
    )
    if match:
        return float(match.group(1).replace(",", ""))

    print(f"DEBUG Page Title: {title}")
    print(f"DEBUG Body Snippet: {body_text[:600]!r}")
    for hit_url, hit_body in api_hits[:5]:
        print(f"DEBUG API Hit: {hit_url} -> {hit_body[:300]!r}")

    raise ValueError("Could not locate 'Buy Gold' spot price; see DEBUG lines above.")


def load_last_price() -> float | None:
    if not STATE_FILE.exists():
        return None
    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return float(data["last_price"])


def save_last_price(price: float) -> None:
    STATE_FILE.write_text(json.dumps({"last_price": price}, indent=2) + "\n", encoding="utf-8")


def send_alert(prev_price: float, curr_price: float, pct_change: float) -> None:
    body = (
        f"Gold AUD jumped +{pct_change:.2f}%: "
        f"${prev_price:,.2f} -> ${curr_price:,.2f}"
    ).encode("utf-8")
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=body,
        headers={
            "Title": "ABC Bullion Gold +0.75% Alert",
            "Priority": "high",
            "Tags": "chart_with_upwards_trend,coin",
        },
        method="POST",
    )
    urllib.request.urlopen(req, timeout=15)


if __name__ == "__main__":
    current_price = fetch_gold_aud(HOME_URL)
    previous_price = load_last_price()

    print(f"Polled Gold AUD price: {current_price:,.2f}")
    if previous_price is None:
        save_last_price(current_price)
        print("Baseline recorded; no previous price to compare.")
    else:
        pct_change = ((current_price - previous_price) / previous_price) * 100.0
        print(f"Previous price: {previous_price:,.2f} | Change: {pct_change:+.2f}%")
        if current_price >= previous_price * (1.0 + PCT_THRESHOLD):
            send_alert(previous_price, current_price, pct_change)
            save_last_price(current_price)
            print("Threshold met (+0.75% or more); alert sent and baseline updated.")
        else:
            print("Threshold not met; no alert sent.")
