import json
import os
import time
import urllib.request
from pathlib import Path

SPOT_URL = "https://forex-data-feed.swissquote.com/public-quotes/bboquotes/instrument/XAU/AUD"
STATE_FILE = Path("last_price.json")
PCT_THRESHOLD = 0.006  # 0.6% increase over the immediately preceding price
NTFY_TOPIC = os.environ["NTFY_TOPIC"]

POLL_INTERVAL_SEC = 90   # Sample once every 90 seconds
RUN_DURATION_SEC = 510   # 8.5-minute window (leaves 90s buffer for 10-min cron)


def fetch_gold_aud() -> float:
    req = urllib.request.Request(
        SPOT_URL,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Accept": "application/json",
        },
    )
    raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8")
    data = json.loads(raw)
    profiles = data[0]["spreadProfilePrices"]
    return float(profiles[0]["ask"])


def load_state() -> tuple[float | None, float | None]:
    if not STATE_FILE.exists():
        return None, None
    data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    last_price = float(data["last_price"]) if data.get("last_price") is not None else None
    high_tide = float(data["high_tide"]) if data.get("high_tide") is not None else last_price
    return last_price, high_tide


def save_state(last_price: float, high_tide: float) -> None:
    payload = {
        "last_price": last_price,
        "high_tide": high_tide,
    }
    STATE_FILE.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def send_alert(title: str, body: str, priority: str = "high") -> None:
    req = urllib.request.Request(
        f"https://ntfy.sh/{NTFY_TOPIC}",
        data=body.encode("utf-8"),
        headers={
            "Title": title,
            "Priority": priority,
            "Tags": "chart_with_upwards_trend,coin",
        },
        method="POST",
    )
    urllib.request.urlopen(req, timeout=15)


if __name__ == "__main__":
    previous_price, high_tide = load_state()
    deadline = time.monotonic() + RUN_DURATION_SEC
    sample_num = 0

    while True:
        sample_num += 1
        try:
            current_price = fetch_gold_aud()
            if previous_price is None:
                high_tide = current_price
                print(f"[{sample_num}] Initial baseline & high tide recorded: ${current_price:,.2f}")
            else:
                pct_change = ((current_price - previous_price) / previous_price) * 100.0
                is_step_spike = current_price >= previous_price * (1.0 + PCT_THRESHOLD)
                is_new_high_tide = high_tide is None or current_price > high_tide

                print(
                    f"[{sample_num}] Spot: ${current_price:,.2f} | "
                    f"Prev: ${previous_price:,.2f} ({pct_change:+.2f}%) | "
                    f"High Tide: ${high_tide:,.2f}"
                )

                if is_new_high_tide:
                    prev_high = high_tide
                    high_tide = current_price
                    if is_step_spike:
                        send_alert(
                               "Gold AUD +0.6% Spike Alert",                     
                            f"Gold AUD jumped +{pct_change:.2f}%: ${previous_price:,.2f} -> ${current_price:,.2f}",
                        )
                        time.sleep(1)
                        send_alert(
                            "Gold AUD New High Tide",
                            f"New high tide ${current_price:,.2f} (prev peak ${prev_high:,.2f})",
                        )
                    else:
                        send_alert(
                            "Gold AUD New High Tide (1/2)",
                            f"New high tide ${current_price:,.2f} ({pct_change:+.2f}% step; prev peak ${prev_high:,.2f})",
                        )
                        time.sleep(1)
                        send_alert(
                            "Gold AUD New High Tide (2/2)",
                            f"Check spot at ${current_price:,.2f} (prev ${previous_price:,.2f})",
                        )
                    print(" -> New high tide; two alerts sent.")
                elif is_step_spike:
                    send_alert(
                        "Gold AUD +0.75% Spike Alert",
                        f"Gold AUD spiked +{pct_change:.2f}%: ${previous_price:,.2f} -> ${current_price:,.2f}",
                    )
                    print(" -> Step spike threshold met (+0.75%+); single alert sent.")

            save_state(current_price, high_tide)
            previous_price = current_price
        except Exception as exc:
            print(f"[{sample_num}] Poll error (retrying next tick): {exc}")

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        time.sleep(min(POLL_INTERVAL_SEC, remaining))
