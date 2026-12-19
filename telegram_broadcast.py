"""Daily public Telegram channel broadcast for BharatMandi.

Zero-cost, zero-server-ping automated channel publisher powered by GitHub Actions:
1. Daily Top APMC Rates (median-filtered to avoid retail outliers)
2. Daily Tezi/Mandi (biggest price jumps vs previous day's data branch commit)
3. Automated Krishi Mausam Rain Alerts (from weather.json when rain_prob >= 60%)
4. Auto-generated Daily Rate Poster PNG (sent via Telegram sendPhoto)
5. Weekly Sunday Farmer Poll (sent via Telegram sendPoll)
"""

import argparse
import datetime
import io
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
import uuid

TODAY_URL = "https://cdn.jsdelivr.net/gh/systemiclogics-beep/mandi-rates@data/today.json"
WEATHER_URL = "https://cdn.jsdelivr.net/gh/systemiclogics-beep/mandi-rates@data/weather.json"
PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.bharatmandi.kisan"

FEATURED_CROPS = [
    ("onion", "🧅", "प्याज", "Onion"),
    ("potato", "🥔", "आलू", "Potato"),
    ("wheat", "🌾", "गेहूं", "Wheat"),
    ("mustard", "🟡", "सरसों", "Mustard"),
    ("garlic", "🧄", "लहसुन", "Garlic"),
    ("soyabean", "🫘", "सोयाबीन", "Soyabean"),
]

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


def fetch_json(url: str, local_path: str | None = None) -> dict:
    if local_path and os.path.exists(local_path):
        with open(local_path, "r", encoding="utf-8") as f:
            return json.load(f)
    req = urllib.request.Request(url, headers={"User-Agent": "BharatMandi-Broadcast/2.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_previous_today_data() -> dict | None:
    """Reads an earlier commit of today.json from git origin/data~4 (approx yesterday) if available."""
    for ref in ("origin/data~4:today.json", "origin/data~2:today.json", "origin/data~1:today.json"):
        try:
            out = subprocess.check_output(
                ["git", "show", ref],
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
            return json.loads(out.decode("utf-8"))
        except Exception:
            continue
    return None


def _to_int(val) -> int:
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return 0


def _pick_top_entries(records: list[dict], crop_key: str, limit: int = 2) -> list[dict]:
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

    modals = sorted(x[1] for x in candidates)
    median_modal = modals[len(modals) // 2]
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


def compute_tezi_mandi(today_data: dict, prev_data: dict | None, limit: int = 2) -> list[dict]:
    """Compare median modal prices of featured crops vs previous snapshot."""
    if not prev_data:
        return []

    def median_by_crop(records: list[dict]) -> dict[str, int]:
        buckets: dict[str, list[int]] = {c[0]: [] for c in FEATURED_CROPS}
        for r in records:
            comm = str(r.get("commodity", "")).lower()
            modal = _to_int(r.get("modal_price"))
            if modal <= 0:
                continue
            for crop_key, *_ in FEATURED_CROPS:
                if crop_key in comm:
                    buckets[crop_key].append(modal)
                    break
        result = {}
        for k, vals in buckets.items():
            if len(vals) >= 3:
                vals.sort()
                result[k] = vals[len(vals) // 2]
        return result

    now_med = median_by_crop(today_data.get("records", []))
    prev_med = median_by_crop(prev_data.get("records", []))

    movers = []
    for crop_key, emoji, hi_name, en_name in FEATURED_CROPS:
        if crop_key in now_med and crop_key in prev_med and prev_med[crop_key] > 0:
            diff = now_med[crop_key] - prev_med[crop_key]
            pct = (diff / prev_med[crop_key]) * 100.0
            # Filter out tiny noise (< ₹25 or < 1.5%) and extreme data glitches (> 35%)
            if abs(diff) >= 25 and 1.5 <= abs(pct) <= 35.0:
                movers.append({
                    "key": crop_key,
                    "emoji": emoji,
                    "hi": hi_name,
                    "en": en_name,
                    "diff": diff,
                    "modal": now_med[crop_key],
                })

    movers.sort(key=lambda x: abs(x["diff"]), reverse=True)
    return movers[:limit]


def extract_rain_alerts(weather_data: dict | None, threshold: int = 60, limit: int = 4) -> list[tuple[str, int]]:
    """Find hubs with rain probability >= threshold% from weather.json."""
    if not weather_data:
        return []
    weather_map = weather_data.get("weather", {})
    if not isinstance(weather_map, dict):
        return []

    alerts = []
    for city_key, info in weather_map.items():
        if not isinstance(info, dict):
            continue
        rain_prob = _to_int(info.get("rain_prob"))
        if rain_prob >= threshold:
            city_name = str(city_key).replace("_", " ").title()
            alerts.append((city_name, rain_prob))

    alerts.sort(key=lambda x: x[1], reverse=True)
    return alerts[:limit]


def build_broadcast_payload(
    today_data: dict,
    weather_data: dict | None = None,
    prev_data: dict | None = None,
    today_str: str | None = None,
) -> tuple[str, list[dict], list[dict], list[tuple[str, int]]]:
    """Returns (caption_text, poster_rows, movers, rain_alerts)."""
    records = today_data.get("records", [])
    if not records:
        raise ValueError("No records available for broadcast")

    if not today_str:
        today_str = datetime.datetime.now(datetime.timezone.utc).strftime("%d-%m-%Y")

    fresh_records = [r for r in records if str(r.get("arrival_date", "")) == today_str]
    source_records = fresh_records if len(fresh_records) >= 200 else records

    states = {str(r.get("state", "")).strip() for r in records if r.get("state")}
    markets = {str(r.get("market", "")).strip() for r in records if r.get("market")}

    movers = compute_tezi_mandi(today_data, prev_data)
    rain_alerts = extract_rain_alerts(weather_data)

    poster_rows = []
    lines = [
        f"🌾 आज के ताज़ा मंडी भाव ({today_str})",
        f"📊 {len(markets):,}+ मंडियां | {len(states)} राज्य अपडेटेड",
        "",
    ]

    for crop_key, emoji, hi_name, en_name in FEATURED_CROPS:
        picked = _pick_top_entries(source_records, crop_key, limit=1)
        if not picked:
            continue
        r = picked[0]
        market = str(r.get("market", "")).strip()
        state = str(r.get("state", "")).strip()
        st_code = STATE_SHORT.get(state, state)
        min_p = _to_int(r.get("min_price"))
        max_p = _to_int(r.get("max_price"))
        modal = _to_int(r.get("modal_price"))
        price_str = f"₹{modal:,}" if min_p == max_p else f"₹{min_p:,}–₹{max_p:,}"
        lines.append(f"{emoji} {hi_name}: {market} ({st_code}) {price_str}/क्विंटल")
        poster_rows.append({
            "crop": en_name,
            "market": f"{market} ({st_code})",
            "min": min_p,
            "max": max_p,
            "modal": modal,
        })

    if not poster_rows:
        raise ValueError("Could not build any featured crop sections")

    if movers:
        lines.append("")
        mover_parts = []
        for m in movers:
            arrow = "🔺" if m["diff"] > 0 else "🔻"
            sign = "+" if m["diff"] > 0 else "-"
            mover_parts.append(f"{arrow} {m['hi']} {sign}₹{abs(m['diff']):,}")
        lines.append("📈 तेज़ी/मंदी: " + " | ".join(mover_parts))

    if rain_alerts:
        lines.append("")
        rain_str = ", ".join(f"{city} ({prob}%)" for city, prob in rain_alerts)
        lines.append(f"🌧️ बारिश अलर्ट: {rain_str}")

    lines.extend([
        "",
        "📲 अपने जिले की मंडी और मौसम देखने के लिए ऐप डाउनलोड करें:",
        PLAY_STORE_URL,
        "",
        "🙏 किसान भाइयों के साथ शेयर करें | #MandiBhav #BharatMandi",
    ])

    caption = "\n".join(lines)
    # Telegram sendPhoto caption limit is 1024 chars
    if len(caption) > 1000:
        caption = caption[:997] + "..."
    return caption, poster_rows, movers, rain_alerts


def format_broadcast_message(data: dict, today_str: str | None = None) -> str:
    caption, _, _, _ = build_broadcast_payload(data, today_str=today_str)
    return caption


def _load_font(size: int, bold: bool = False):
    from PIL import ImageFont

    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            "C:/Windows/Fonts/arial.ttf",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def generate_poster_png(
    today_str: str,
    poster_rows: list[dict],
    movers: list[dict],
    rain_alerts: list[tuple[str, int]],
    total_markets: int,
) -> bytes | None:
    """Renders a crisp, shareable BharatMandi daily poster card as PNG bytes."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None

    width = 1080
    row_h = 92
    extra_h = (70 if movers else 0) + (70 if rain_alerts else 0)
    height = 240 + len(poster_rows) * row_h + extra_h + 150

    img = Image.new("RGB", (width, height), "#F4F7F2")
    draw = ImageDraw.Draw(img)

    # Header banner
    draw.rectangle([0, 0, width, 195], fill="#14532D")
    draw.rectangle([0, 185, width, 195], fill="#F59E0B")

    f_title = _load_font(54, bold=True)
    f_sub = _load_font(28, bold=False)
    f_crop = _load_font(34, bold=True)
    f_mkt = _load_font(24, bold=False)
    f_price = _load_font(34, bold=True)
    f_badge = _load_font(26, bold=True)
    f_footer = _load_font(28, bold=True)

    draw.text((52, 34), "BHARAT MANDI - DAILY BHAV", fill="#FFFFFF", font=f_title)
    draw.text(
        (52, 112),
        f"Live Government APMC Rates  |  {today_str}  |  {total_markets:,}+ Mandis",
        fill="#D1FAE5",
        font=f_sub,
    )

    y = 225
    for idx, row in enumerate(poster_rows):
        card_top = y
        card_bottom = y + row_h - 14
        bg = "#FFFFFF" if idx % 2 == 0 else "#F9FBF8"
        draw.rounded_rectangle(
            [40, card_top, width - 40, card_bottom],
            radius=16,
            fill=bg,
            outline="#DCE7D8",
            width=2,
        )
        draw.text((68, card_top + 10), row["crop"].upper(), fill="#14532D", font=f_crop)
        draw.text((68, card_top + 48), row["market"], fill="#4B5563", font=f_mkt)

        price_txt = (
            f"Rs {row['modal']:,} / qtl"
            if row["min"] == row["max"]
            else f"Rs {row['min']:,} - {row['max']:,} / qtl"
        )
        bbox = draw.textbbox((0, 0), price_txt, font=f_price)
        tw = bbox[2] - bbox[0]
        draw.text((width - 68 - tw, card_top + 20), price_txt, fill="#111827", font=f_price)
        y += row_h

    if movers:
        mover_txt = "TOP MOVERS:  " + "   |   ".join(
            f"{m['en']} {'+' if m['diff'] > 0 else '-'}Rs {abs(m['diff']):,}" for m in movers
        )
        draw.rounded_rectangle(
            [40, y + 4, width - 40, y + 60],
            radius=12,
            fill="#ECFDF5",
            outline="#10B981",
            width=2,
        )
        draw.text((64, y + 17), mover_txt, fill="#065F46", font=f_badge)
        y += 70

    if rain_alerts:
        rain_txt = "RAIN ALERT:  " + ", ".join(f"{c} ({p}%)" for c, p in rain_alerts)
        draw.rounded_rectangle(
            [40, y + 4, width - 40, y + 60],
            radius=12,
            fill="#EFF6FF",
            outline="#3B82F6",
            width=2,
        )
        draw.text((64, y + 17), rain_txt, fill="#1E40AF", font=f_badge)
        y += 70

    # Footer CTA
    footer_top = height - 115
    draw.rectangle([0, footer_top, width, height], fill="#14532D")
    cta = "Download BharatMandi on Google Play  -  Free Mandi Rates & Weather"
    bbox = draw.textbbox((0, 0), cta, font=f_footer)
    tw = bbox[2] - bbox[0]
    draw.text(((width - tw) // 2, footer_top + 40), cta, fill="#FEF3C7", font=f_footer)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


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


def send_telegram_photo(bot_token: str, chat_id: str, png_bytes: bytes, caption: str) -> dict:
    boundary = f"----BharatMandi{uuid.uuid4().hex}"
    body = bytearray()

    def add_field(name: str, value: str):
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(f"{value}\r\n".encode("utf-8"))

    add_field("chat_id", chat_id)
    add_field("caption", caption)

    body.extend(f"--{boundary}\r\n".encode("utf-8"))
    body.extend(b'Content-Disposition: form-data; name="photo"; filename="bharatmandi_daily.png"\r\n')
    body.extend(b"Content-Type: image/png\r\n\r\n")
    body.extend(png_bytes)
    body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))

    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"
    req = urllib.request.Request(
        url,
        data=bytes(body),
        method="POST",
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def send_weekly_poll(bot_token: str, chat_id: str) -> dict:
    url = f"https://api.telegram.org/bot{bot_token}/sendPoll"
    payload = urllib.parse.urlencode({
        "chat_id": chat_id,
        "question": "🌾 इस हफ्ते आप किस फसल का भाव सबसे ज़्यादा देख रहे हैं?",
        "options": json.dumps([
            "🧅 प्याज (Onion)",
            "🌾 गेहूं (Wheat)",
            "🥔 आलू (Potato)",
            "🟡 सरसों (Mustard)",
            "🧄 लहसुन / सोयाबीन (Garlic / Soyabean)",
        ], ensure_ascii=False),
        "is_anonymous": "true",
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Broadcast daily BharatMandi highlights to Telegram channel")
    parser.add_argument("--dry-run", action="store_true", help="Print caption & test poster without posting")
    parser.add_argument("--save-poster", default=None, help="Optional path to save generated PNG poster")
    parser.add_argument("--local-json", default=None, help="Optional local today.json path")
    parser.add_argument("--force-poll", action="store_true", help="Force sending the weekly farmer poll")
    args = parser.parse_args()

    today_str = datetime.datetime.now(datetime.timezone.utc).strftime("%d-%m-%Y")
    today_data = fetch_json(TODAY_URL, args.local_json)
    try:
        weather_data = fetch_json(WEATHER_URL)
    except Exception:
        weather_data = None
    prev_data = fetch_previous_today_data()

    caption, poster_rows, movers, rain_alerts = build_broadcast_payload(
        today_data,
        weather_data=weather_data,
        prev_data=prev_data,
        today_str=today_str,
    )
    markets = {str(r.get("market", "")).strip() for r in today_data.get("records", []) if r.get("market")}
    png_bytes = generate_poster_png(today_str, poster_rows, movers, rain_alerts, len(markets))

    if args.save_poster and png_bytes:
        with open(args.save_poster, "wb") as f:
            f.write(png_bytes)

    if args.dry_run:
        print(caption)
        print(f"\n[DRY-RUN] Poster PNG generated: {len(png_bytes) if png_bytes else 0} bytes | Caption len: {len(caption)}")
        return 0

    bot_token = os.environ.get("TG_BOT_TOKEN", "").strip()
    channel_id = os.environ.get("TG_CHANNEL_ID", "").strip()
    if not bot_token or not channel_id:
        print("TG_BOT_TOKEN or TG_CHANNEL_ID not configured. Skipping public channel broadcast.")
        return 0

    if png_bytes:
        result = send_telegram_photo(bot_token, channel_id, png_bytes, caption)
    else:
        result = send_telegram_message(bot_token, channel_id, caption)

    if not result.get("ok"):
        print(f"Telegram broadcast failed: {result}", file=sys.stderr)
        return 1
    print(f"Broadcast succeeded to {channel_id} (message_id={result.get('result', {}).get('message_id')})")

    # Send weekly engagement poll every Sunday (weekday() == 6) or when forced
    is_sunday = datetime.datetime.now(datetime.timezone.utc).weekday() == 6
    if is_sunday or args.force_poll:
        poll_res = send_weekly_poll(bot_token, channel_id)
        print(f"Weekly poll sent: ok={poll_res.get('ok')}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
