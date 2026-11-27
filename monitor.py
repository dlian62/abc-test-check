import json
import os
import re
import urllib.request
from pathlib import Path
from bs4 import BeautifulSoup

HOME_URL = "https://www.abcbullion.com"
STATE_FILE = Path("last_price.json")
PCT_THRESHOLD = 0.0075  # 0.75% increase over the previous spot price
NTFY_TOPIC = os.environ["NTFY_TOPIC"]


def fetch_gold_aud(url: str) -> float:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept-Language": "en-AU,en;q=0.9",
        },
    )
    html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    text = soup.get_text(" ", strip=True)

    # Match "Buy Gold" followed by a price figure like 5522.39oz or $5,522.39
    match = re.search(r"Buy\s+Gold\s+\$?\s*([0-9]{1,3}(?:,[0-9]{3})*\.[0-9]{2})", text, re.IGNORECASE)
    if not match:
        raise ValueError("Could not find 'Buy Gold' spot price in fetched HTML.")

    return float(match.group(1).replace(",", ""))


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

    print(f"Polled Gold price: {current_price:,.2f}")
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
