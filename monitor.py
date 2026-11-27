import json
import os
import urllib.request
from pathlib import Path

SPOT_URL = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/AUD"
STATE_FILE = Path("last_price.json")
PCT_THRESHOLD = 0.0075  # 0.75% increase over the previous spot price
NTFY_TOPIC = os.environ["NTFY_TOPIC"]


def fetch_gold_aud() -> float:
    req = urllib.request.Request(
        SPOT_URL,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json",
        },
    )
    raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8")
    data = json.loads(raw)
    profiles = data[0]["spreadProfilePrices"]
    return float(profiles[0]["ask"])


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
            "Title": "Gold AUD +0.75% Spot Alert",
            "Priority": "high",
            "Tags": "chart_with_upwards_trend,coin",
        },
        method="POST",
    )
    urllib.request.urlopen(req, timeout=15)


if __name__ == "__main__":
    current_price = fetch_gold_aud()
    previous_price = load_last_price()

    print(f"Polled Gold AUD spot: ${current_price:,.2f}")
    if previous_price is None:
        save_last_price(current_price)
        print("Baseline recorded; no previous price to compare.")
    else:
        pct_change = ((current_price - previous_price) / previous_price) * 100.0
        print(f"Previous price: ${previous_price:,.2f} | Change: {pct_change:+.2f}%")
        if current_price >= previous_price * (1.0 + PCT_THRESHOLD):
            send_alert(previous_price, current_price, pct_change)
            save_last_price(current_price)
            print("Threshold met (+0.75% or more); alert sent and baseline updated.")
        else:
            print("Threshold not met; no alert sent.")
