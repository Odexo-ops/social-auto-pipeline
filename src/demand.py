"""How much people want a story right now, so long videos lead with what viewers are already looking for.

Signals per candidate story:
- YouTube: views on videos about it uploaded in the last 72 hours (UK), via the Data API search
- how many different publishers report it
- whether it matches a Google Trends search in the UK"""
import math
import time
from datetime import datetime, timedelta, timezone

from .common import HTTP, env, log

API = "https://www.googleapis.com/youtube/v3"


def youtube_views(query: str, key: str, hours: int = 72) -> int:
    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r = HTTP.get(f"{API}/search", timeout=20, params={
        "part": "id", "q": query, "type": "video", "maxResults": 10, "order": "relevance",
        "publishedAfter": since, "regionCode": "GB", "relevanceLanguage": "en", "key": key})
    r.raise_for_status()
    ids = [i["id"]["videoId"] for i in r.json().get("items", []) if i.get("id", {}).get("videoId")]
    if not ids:
        return 0
    s = HTTP.get(f"{API}/videos", timeout=20, params={"part": "statistics", "id": ",".join(ids), "key": key})
    s.raise_for_status()
    return sum(int(v["statistics"].get("viewCount", 0)) for v in s.json().get("items", []))


def score(candidates: list[dict], items: list[dict], max_queries: int = 12) -> list[dict]:
    """Adds "demand" (and the parts it came from) to each candidate and sorts best first."""
    key = env("YOUTUBE_API_KEY", required=False)
    by_id = {i["id"]: i for i in items}
    for n, c in enumerate(candidates):
        ids = [i for i in c.get("item_ids", []) if i in by_id]
        c["n_sources"] = len({by_id[i]["source"] for i in ids})
        c["trending"] = any(by_id[i].get("trending_search") for i in ids)
        c["yt_views"] = None
        if key and n < max_queries and str(c.get("search", "")).strip():
            try:
                c["yt_views"] = youtube_views(c["search"], key)
                time.sleep(0.2)
            except Exception as e:  # noqa: BLE001 - quota or network: use the other signals
                log.warning("demand: youtube search failed for %r: %s", c["search"], str(e)[:150])
        views = c["yt_views"] or 0
        c["demand"] = round(math.log10(views + 1) + 0.8 * c["n_sources"] + (1.5 if c["trending"] else 0)
                            + (0.6 if c.get("about") == "storyline" else 0), 2)
    candidates.sort(key=lambda c: -c["demand"])
    for c in candidates:
        log.info("demand: %5.2f  views=%s sources=%d trending=%s  %s", c["demand"], c["yt_views"], c["n_sources"],
                 c["trending"], c.get("label") or c.get("search"))
    return candidates
