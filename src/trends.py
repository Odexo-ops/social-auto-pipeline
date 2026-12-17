"""Collect trending topics from free sources. Every source is best-effort:
if one fails (blocked, rate-limited, format change) the others still work."""
import xml.etree.ElementTree as ET

from .common import HTTP, env, log


def google_trends(geo: str) -> list[str]:
    url = f"https://trends.google.com/trending/rss?geo={geo}"
    r = HTTP.get(url, timeout=20)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    return [i.findtext("title", "").strip() for i in root.iter("item") if i.findtext("title")]


def youtube_trending(region: str, category_id: str) -> list[str]:
    key = env("YOUTUBE_API_KEY", required=False)
    if not key:
        return []
    params = {"part": "snippet", "chart": "mostPopular", "regionCode": region,
              "maxResults": 25, "key": key}
    if category_id:
        params["videoCategoryId"] = category_id
    r = HTTP.get("https://www.googleapis.com/youtube/v3/videos", params=params, timeout=20)
    r.raise_for_status()
    return [i["snippet"]["title"] for i in r.json().get("items", [])]


def reddit_top(sub: str) -> list[str]:
    # Reddit often blocks cloud IPs; failure here is expected sometimes.
    r = HTTP.get(f"https://www.reddit.com/r/{sub}/top/.rss?t=day", timeout=20)
    r.raise_for_status()
    root = ET.fromstring(r.content)
    ns = {"a": "http://www.w3.org/2005/Atom"}
    return [e.findtext("a:title", "", ns).strip() for e in root.findall("a:entry", ns)][:15]


def collect(cfg: dict) -> dict[str, list[str]]:
    t = cfg["trends"]
    out: dict[str, list[str]] = {}
    jobs = [(f"google_trends_{g}", google_trends, (g,)) for g in t["google_trends_geo"]]
    jobs.append(("youtube_trending", youtube_trending, (t["youtube_region"], t["youtube_category_id"])))
    jobs += [(f"reddit_{s}", reddit_top, (s,)) for s in t["reddit_subreddits"]]
    for name, fn, args in jobs:
        try:
            items = fn(*args)
            if items:
                out[name] = items[:20]
            log.info("trends: %s -> %d items", name, len(items))
        except Exception as e:  # noqa: BLE001 - best effort
            log.warning("trends: %s failed: %s", name, e)
    if not out:
        raise RuntimeError("No trend source returned data")
    return out
