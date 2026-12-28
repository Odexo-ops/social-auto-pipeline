"""Read public view counts of earlier videos so new topics lean towards what works."""
import time

from .common import HTTP, env, log

MIN_AGE_DAYS = 3      # newer videos have not had a fair chance yet
MIN_VIDEOS = 6        # fewer than this is noise, not a pattern


def performance(history: list[dict], mode: str) -> dict:
    key = env("YOUTUBE_API_KEY", required=False)
    cutoff = time.time() - MIN_AGE_DAYS * 86400
    vids = {}
    for h in history:
        res = str(h.get("results", {}).get("youtube", ""))
        if h.get("mode") == mode and res.startswith("ok ") and h.get("ts", 0) < cutoff:
            vids[res[3:].strip()] = h
    if not key or len(vids) < MIN_VIDEOS:
        return {}
    try:
        r = HTTP.get("https://www.googleapis.com/youtube/v3/videos", timeout=20,
                     params={"part": "statistics", "id": ",".join(list(vids)[-50:]), "key": key})
        r.raise_for_status()
        rows = [{"topic": vids[i["id"]]["topic"], "show": vids[i["id"]].get("show"),
                 "format": vids[i["id"]].get("format"), "views": int(i["statistics"].get("viewCount", 0))}
                for i in r.json().get("items", [])]
    except Exception as e:  # noqa: BLE001 - only a hint, never stop a run for it
        log.warning("stats failed: %s", type(e).__name__)
        return {}
    if len(rows) < MIN_VIDEOS:
        return {}
    rows.sort(key=lambda x: -x["views"])
    log.info("stats: best video so far: %s", rows[0])
    return {"best": rows[:3], "worst": rows[-3:]}
