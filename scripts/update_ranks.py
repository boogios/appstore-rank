import json
import os
from datetime import datetime, timedelta, timezone
import requests

KST = timezone(timedelta(hours=9))
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

COUNTRIES = [
    "kr", "us", "jp", "gb", "de", "fr", "ca", "au", "tw", "vn", "sg", "br",
    "cn", "hk", "th", "id", "my", "ph", "in", "mx", "es", "it", "nl", "se",
    "no", "dk", "fi", "ch", "at", "be", "pl", "pt", "ie", "nz", "tr", "sa",
    "ae", "il", "za", "ar", "cl", "co", "pe", "ua", "cz", "ro", "hu", "gr",
]

FEEDS = {
    "top-paid": "toppaidapplications",
    "top-free": "topfreeapplications",
    "top-grossing": "topgrossingapplications",
}


def fetch_apple_rss(country: str, rss_name: str, limit: int = 50) -> list[dict]:
    url = f"https://itunes.apple.com/{country}/rss/{rss_name}/limit={limit}/json"
    resp = requests.get(url, timeout=10)
    resp.raise_for_status()
    entries = resp.json().get("feed", {}).get("entry", [])
    if isinstance(entries, dict):
        entries = [entries]
    items = []
    for idx, e in enumerate(entries, start=1):
        app_id = str(e.get("id", {}).get("attributes", {}).get("im:id", ""))
        name = e.get("im:name", {}).get("label", "")
        artist = e.get("im:artist", {}).get("label", "")
        price_obj = e.get("im:price", {})
        price_amount = float(price_obj.get("attributes", {}).get("amount", 0) or 0)
        price_display = "무료" if price_amount == 0 else price_obj.get("label", "")
        category = e.get("category", {}).get("attributes", {}).get("label", "")
        images = e.get("im:image", [])
        icon_url = images[-1].get("label", "") if images else ""
        link = ""
        links = e.get("link", [])
        if isinstance(links, dict):
            links = [links]
        for lnk in links:
            if lnk.get("attributes", {}).get("rel") == "alternate":
                link = lnk.get("attributes", {}).get("href", "")
                break
        if not link:
            link = e.get("id", {}).get("label", "")
        items.append({
            "rank": idx,
            "id": app_id,
            "name": name,
            "artist": artist,
            "price": price_display,
            "category": category,
            "icon": icon_url,
            "url": link,
            "is_mine": "boogios" in artist.lower() or "sangwoo" in artist.lower(),
            "est_revenue": "",
            "est_downloads": "",
        })
    return items


def fetch_sensortower_estimates(app_ids: list[str]) -> dict[str, dict]:
    out = {}
    clean = [aid for aid in app_ids if aid and aid.isdigit()]
    for i in range(0, len(clean), 25):
        chunk = clean[i : i + 25]
        try:
            r = requests.get(
                f"https://app.sensortower.com/api/ios/apps?app_ids={','.join(chunk)}",
                timeout=8,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            if r.status_code != 200:
                continue
            for a in r.json().get("apps", []):
                aid = str(a.get("app_id", ""))
                rev = (a.get("humanized_worldwide_last_month_revenue") or {}).get("string") or ""
                dls = (a.get("humanized_worldwide_last_month_downloads") or {}).get("string") or ""
                out[aid] = {"est_revenue": rev, "est_downloads": dls}
        except Exception:
            continue
    return out


def apply_deltas(items: list[dict], prev_items: list[dict] | None) -> list[dict]:
    if not prev_items:
        for it in items:
            it["delta"] = None
            it["delta_type"] = "none"
        return items
    prev_map = {str(p["id"]): p["rank"] for p in prev_items if p.get("id")}
    for it in items:
        aid = str(it["id"])
        if aid not in prev_map:
            it["delta"] = None
            it["delta_type"] = "new"
        else:
            diff = prev_map[aid] - it["rank"]
            it["delta"] = diff
            it["delta_type"] = "up" if diff > 0 else ("down" if diff < 0 else "same")
    return items


def main():
    os.makedirs(DATA_DIR, exist_ok=True)
    today = datetime.now(KST).strftime("%Y-%m-%d")
    st_cache: dict[str, dict] = {}

    for cc in COUNTRIES:
        out_path = os.path.join(DATA_DIR, f"{cc}.json")
        prev_data = {}
        if os.path.exists(out_path):
            try:
                with open(out_path, "r", encoding="utf-8") as f:
                    prev_data = json.load(f)
            except Exception:
                prev_data = {}

        prev_date = prev_data.get("date") if prev_data.get("date") != today else prev_data.get("prev_date")
        country_payload = {
            "country": cc,
            "date": today,
            "prev_date": prev_date,
            "feeds": {},
        }

        for feed_key, rss_name in FEEDS.items():
            try:
                items = fetch_apple_rss(cc, rss_name, limit=50)
            except Exception as exc:
                print(f"[warn] {cc}/{feed_key}: {exc}")
                items = prev_data.get("feeds", {}).get(feed_key, [])

            missing_ids = [it["id"] for it in items if it["id"] not in st_cache]
            if missing_ids:
                st_cache.update(fetch_sensortower_estimates(missing_ids))

            for it in items:
                est = st_cache.get(it["id"])
                if est:
                    it["est_revenue"] = est["est_revenue"]
                    it["est_downloads"] = est["est_downloads"]

            prev_items = prev_data.get("feeds", {}).get(feed_key) if prev_data.get("date") != today else None
            if prev_items is None and prev_data.get("date") == today:
                prev_items = None
            apply_deltas(items, prev_items)
            country_payload["feeds"][feed_key] = items

        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(country_payload, f, ensure_ascii=False, separators=(",", ":"))
        print(f"[ok] {cc}")


if __name__ == "__main__":
    main()
