"""Collect trending topics from free sources. Every source is best-effort:
if one fails (blocked, rate-limited, format change) the others still work.

Google Trends items carry the news headlines/snippets that explain WHY a term is
trending. Those are passed to the LLM so scripts are built on real reporting
instead of the model's memory (fewer made-up facts). Terms trending in several
target countries at once are ranked first, because they have the widest reach."""
import xml.etree.ElementTree as ET

from .common import HTTP, env, log


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def google_trends(geo: str) -> list[dict]:
    r = HTTP.get(f"https://trends.google.com/trending/rss?geo={geo}", timeout=20)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    out = []
    for item in root.iter("item"):
        entry = {"term": "", "traffic": "", "news": []}
        for child in item:
            name = _local(child.tag)
            if name == "title":
                entry["term"] = (child.text or "").strip()
            elif name == "approx_traffic":
                entry["traffic"] = (child.text or "").strip()
            elif name == "news_item":
                news = {_local(n.tag).replace("news_item_", ""): (n.text or "").strip() for n in child}
                entry["news"].append({k: news.get(k, "")[:220] for k in ("title", "snippet", "source")})
        if entry["term"]:
            entry["news"] = entry["news"][:2]
            out.append(entry)
    return out


def youtube_trending(region: str, category_id: str) -> list[dict]:
    key = env("YOUTUBE_API_KEY", required=False)
    if not key:
        return []
    params = {"part": "snippet", "chart": "mostPopular", "regionCode": region,
              "maxResults": 25, "key": key}
    if category_id:
        params["videoCategoryId"] = category_id
    r = HTTP.get("https://www.googleapis.com/youtube/v3/videos", params=params, timeout=20)
    r.raise_for_status()
    return [{"term": i["snippet"]["title"], "traffic": "", "news": []} for i in r.json().get("items", [])]


def reddit_top(sub: str) -> list[dict]:
    r = HTTP.get(f"https://www.reddit.com/r/{sub}/top/.rss?t=day", timeout=20)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    return [{"term": e.findtext("a:title", "", ns).strip(), "traffic": "", "news": []}
            for e in root.findall("a:entry", ns)][:15]


def _cross_country(by_geo: dict[str, list[dict]]) -> list[dict]:
    """Merge Google Trends across countries; rank terms trending in more countries first."""
    merged: dict[str, dict] = {}
    for geo, items in by_geo.items():
        for rank, it in enumerate(items):
            key = it["term"].lower()
            m = merged.setdefault(key, {"term": it["term"], "countries": [], "traffic": {},
                                        "best_rank": rank, "news": []})
            m["countries"].append(geo)
            m["traffic"][geo] = it["traffic"]
            m["best_rank"] = min(m["best_rank"], rank)
            if not m["news"] and it["news"]:
                m["news"] = it["news"]
    return sorted(merged.values(), key=lambda m: (-len(m["countries"]), m["best_rank"]))


def collect(cfg: dict) -> dict:
    t = cfg["trends"]
    by_geo: dict[str, list[dict]] = {}
    for geo in t["google_trends_geo"]:
        try:
            items = google_trends(geo)
            by_geo[geo] = items[:20]
            log.info("trends: google %s -> %d items (%d with news)", geo, len(items),
                     sum(1 for i in items if i["news"]))
        except Exception as e:  # noqa: BLE001 - best effort
            log.warning("trends: google %s failed: %s", geo, e)

    out: dict = {"google_trends_ranked": _cross_country(by_geo)[:18]}
    extra = [("youtube_trending", youtube_trending, (t["youtube_region"], t["youtube_category_id"]))]
    extra += [(f"reddit_{s}", reddit_top, (s,)) for s in t["reddit_subreddits"]]
    for name, fn, args in extra:
        try:
            items = fn(*args)
            if items:
                out[name] = items[:15]
            log.info("trends: %s -> %d items", name, len(items))
        except Exception as e:  # noqa: BLE001
            log.warning("trends: %s failed: %s", name, e)
    if not out["google_trends_ranked"] and len(out) == 1:
        raise RuntimeError("No trend source returned data")
    top = [f"{m['term']} ({','.join(m['countries'])})" for m in out["google_trends_ranked"][:5]]
    log.info("trends: top cross-country -> %s", top)
    return out
