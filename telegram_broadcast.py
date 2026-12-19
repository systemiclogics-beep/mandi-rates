"""Daily public Telegram channel broadcast for BharatMandi.

Fetches today's live rates from jsDelivr CDN (or local today.json), formats a
crisp Hindi + English daily mandi highlight post with Google Play link, and
publishes it once per day to a public Telegram channel (e.g. @BharatMandiBhav).
"""

import argparse
from collections import defaultdict
import datetime
import json
import os
import sys
import urllib.parse
import urllib.request

TODAY_URL = "https://cdn.jsdelivr.net/gh/systemiclogics-beep/mandi-rates@data/today.json"
PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.bharatmandi.kisan"

# Featured crops in display order: (substring_match, emoji, Hindi label, English label)
FEATURED_CROPS = [
    ("onion", "🧅", "प्याज", "Onion"),
    ("potato", "🥔", "आलू", "Potato"),
    ("wheat", "🌾", "गेहूं", "Wheat"),
    ("mustard", "🟡", "सरसों", "Mustard"),
    ("garlic", "🧄", "लहसुन", "Garlic"),
    ("soyabean", "🫘", "सोयाबीन", "Soyabean"),
]

# Preferred major hub mandis to highlight when present today
PREFERRED_MARKETS = {
    "lasalgaon", "nashik", "indore", "neemuch", "mandsaur", "jaipur",
    "azadpur", "agra", "kota", "pune", "alwar", "rajkot", "kanpur",
    "bhopal", "ujjain", "dewas", "gondal", "ludhiana", "karnal", "patna",
}

STATE_SHORT = {
    "Maharashtra": "MH",
    "Madhya Pradesh": "MP",
    "Uttar Pradesh": "UP",
    "Rajasthan": "RJ",
    "Gujarat": "GJ",
    "Punjab": "PB",
    "Haryana": "HR",
    "Bihar": "BR",
    "Karnataka": "KA",
    "Andhra Pradesh": "AP",
    "Telangana": "TS",
    "Tamil Nadu": "TN",
    "West Bengal": "WB",
    "Delhi": "DL",
    "Chhattisgarh": "CG",
    "Uttarakhand": "UK",
    "Himachal Pradesh": "HP",
    "Odisha": "OD",
    "Jharkhand": "JH",
    "Assam": "AS",
    "Kerala": "KL",
}


def fetch_today_data(local_path: str | None = None) -> dict:
    if local_path and os.path.exists(local_path):
        with open(local_path, "r", encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(TODAY_URL, headers={"User-Agent": "BharatMandi-Broadcast/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _to_int(val) -> int:
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return 0


def _pick_top_entries(records: list[dict], crop_key: str, limit: int = 2) -> list[dict]:
    """Select up to [limit] distinct representative mandis for a crop."""
    candidates = []
    for r in records:
        comm = str(r.get("commodity", "")).lower()
        if crop_key not in comm:
            continue
        modal = _to_int(r.get("modal_price"))
        min_p = _to_int(r.get("min_price"))
        max_p = _to_int(r.get("max_price"))
        if modal <= 0 or min_p <= 0 or max_p <= 0:
            continue
        market = str(r.get("market", "")).strip()
        if not market:
            continue
        is_hub = any(h in market.lower() for h in PREFERRED_MARKETS)
        candidates.append((is_hub, modal, r))

    if not candidates:
        return []

    # Compute median modal price to avoid retail/hill-station price outliers
    modals = sorted(x[1] for x in candidates)
    median_modal = modals[len(modals) // 2]

    # Prefer major hub mandis first, then closest to median realistic wholesale price
    candidates.sort(key=lambda x: (0 if x[0] else 1, abs(x[1] - median_modal)))

    picked = []
    seen_markets = set()
    for _, _, r in candidates:
        m_key = str(r.get("market", "")).strip().lower()
        if m_key in seen_markets:
            continue
        seen_markets.add(m_key)
        picked.append(r)
        if len(picked) >= limit:
            break
    return picked


def format_broadcast_message(data: dict, today_str: str | None = None) -> str:
    records = data.get("records", [])
    if not records:
        raise ValueError("No records available for broadcast")

    if not today_str:
        today_str = datetime.datetime.now(datetime.timezone.utc).strftime("%d-%m-%Y")

    # Prefer records from today's arrival_date; fall back to full set if needed
    fresh_records = [r for r in records if str(r.get("arrival_date", "")) == today_str]
    source_records = fresh_records if len(fresh_records) >= 200 else records

    states = {str(r.get("state", "")).strip() for r in records if r.get("state")}
    markets = {str(r.get("market", "")).strip() for r in records if r.get("market")}

    lines = [
        f"🌾 आज के ताज़ा मंडी भाव ({today_str})",
        f"📊 {len(markets):,}+ मंडियां | {len(states)} राज्य अपडेटेड",
        "",
    ]

    sections_added = 0
    for crop_key, emoji, hi_name, en_name in FEATURED_CROPS:
        picked = _pick_top_entries(source_records, crop_key, limit=2)
        if not picked:
            continue
        lines.append(f"{emoji} {hi_name} ({en_name})")
        for r in picked:
            market = str(r.get("market", "")).strip()
            state = str(r.get("state", "")).strip()
            st_code = STATE_SHORT.get(state, state)
            min_p = _to_int(r.get("min_price"))
            max_p = _to_int(r.get("max_price"))
            modal = _to_int(r.get("modal_price"))
            if min_p == max_p:
                price_str = f"₹{modal:,}"
            else:
                price_str = f"₹{min_p:,} – ₹{max_p:,} (औसत ₹{modal:,})"
            lines.append(f"• {market} ({st_code}): {price_str}/क्विंटल")
        lines.append("")
        sections_added += 1

    if sections_added == 0:
        raise ValueError("Could not build any featured crop sections")

    lines.extend([
        "📲 अपने जिले की मंडी और मौसम देखने के लिए ऐप डाउनलोड करें:",
        PLAY_STORE_URL,
        "",
        "🙏 किसान भाइयों के साथ शेयर करें | #MandiBhav #BharatMandi",
    ])
    return "\n".join(lines)


def send_telegram_message(bot_token: str, chat_id: str, text: str) -> dict:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "false",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Broadcast daily BharatMandi highlights to Telegram channel")
    parser.add_argument("--dry-run", action="store_true", help="Print message without posting to Telegram")
    parser.add_argument("--local-json", default=None, help="Optional local today.json path")
    args = parser.parse_args()

    data = fetch_today_data(args.local_json)
    message = format_broadcast_message(data)

    if args.dry_run:
        print(message)
        return 0

    bot_token = os.environ.get("TG_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TG_CHANNEL_ID", "").strip()
    if not bot_token or not channel_id:
        print("TG_BOT_TOKEN or TG_CHANNEL_ID not configured. Skipping public channel broadcast.")
        return 0

    result = send_telegram_message(bot_token, channel_id, message)
    if not result.get("ok"):
        print(f"Telegram broadcast failed: {result}", file=sys.stderr)
        return 1
    print(f"Successfully broadcasted daily rates to {channel_id} (message_id={result.get('result', {}).get('message_id')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
