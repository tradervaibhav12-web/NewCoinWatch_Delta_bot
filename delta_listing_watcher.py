#!/usr/bin/env python3
"""
Delta Exchange new-listing watcher.

- Polls the public /v2/products endpoint (no API key needed)
- Compares against the last saved snapshot (seen_products.json)
- Alerts on new products and on state changes (e.g. upcoming -> live)
- Alerts go to Telegram if configured, otherwise printed to console

Setup:
    pip install requests
    (optional) export TELEGRAM_BOT_TOKEN="123456:ABC..."
    (optional) export TELEGRAM_CHAT_ID="123456789"
    (optional) export DELTA_BASE_URL="https://api.delta.exchange"   # global site
Run once:      python delta_listing_watcher.py
Run in a loop: python delta_listing_watcher.py --loop 60     # every 60 seconds

NOTE: Default base URL is Delta Exchange India. Use the global URL above
if your account is on delta.exchange instead.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE_URL = os.getenv("DELTA_BASE_URL", "https://api.india.delta.exchange")
STATE_FILE = Path(os.getenv("STATE_FILE", "seen_products.json"))
TG_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
TG_CHAT = os.getenv("TELEGRAM_CHAT_ID")


def fetch_products():
    r = requests.get(f"{BASE_URL}/v2/products", timeout=20)
    r.raise_for_status()
    data = r.json()
    if not data.get("success", True):
        raise RuntimeError(f"API returned failure: {data}")
    return data["result"]


def slim(p):
    """Keep only the fields we care about."""
    underlying = p.get("underlying_asset") or {}
    return {
        "id": p.get("id"),
        "symbol": p.get("symbol"),
        "contract_type": p.get("contract_type"),
        "underlying": underlying.get("symbol"),
        "state": p.get("state"),
        "launch_time": p.get("launch_time"),
    }


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return None


def save_state(state):
    STATE_FILE.write_text(json.dumps(state, indent=2))


def fmt(p, headline):
    return (
        f"{headline}\n"
        f"Symbol: {p['symbol']}\n"
        f"Underlying: {p['underlying']}\n"
        f"Type: {p['contract_type']}\n"
        f"State: {p['state']}\n"
        f"Launch time: {p['launch_time']}"
    )


def notify(text):
    print("\n" + text + "\n")
    if TG_TOKEN and TG_CHAT:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                json={"chat_id": TG_CHAT, "text": text},
                timeout=15,
            )
        except requests.RequestException as e:
            print(f"Telegram send failed: {e}", file=sys.stderr)


def check_once():
    current = {str(p["id"]): slim(p) for p in fetch_products()}
    previous = load_state()

    if previous is None:
        save_state(current)
        print(f"First run: saved baseline of {len(current)} products. No alerts sent.")
        return

    for pid, p in current.items():
        if pid not in previous:
            notify(fmt(p, "🆕 NEW LISTING on Delta Exchange"))
        elif previous[pid].get("state") != p["state"]:
            old = previous[pid].get("state")
            notify(fmt(p, f"🔄 STATE CHANGE: {old} -> {p['state']}"))

    save_state(current)
    print(f"Checked {len(current)} products at {time.strftime('%Y-%m-%d %H:%M:%S')}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", type=int, default=0, help="poll every N seconds (0 = run once)")
    args = ap.parse_args()

    if args.loop <= 0:
        check_once()
        return

    while True:
        try:
            check_once()
        except Exception as e:  # keep the watcher alive on network errors
            print(f"Error: {e}", file=sys.stderr)
        time.sleep(args.loop)


if __name__ == "__main__":
    main()
