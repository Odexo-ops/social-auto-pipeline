"""Download free stock clips. Uses Pixabay (PIXABAY_API_KEY); falls back to Pexels
(PEXELS_API_KEY) if that key is set instead. Pexels paused new API keys in 2026."""
from pathlib import Path

from .common import HTTP, env, log


def _pixabay(q: str, key: str) -> list[str]:
    r = HTTP.get("https://pixabay.com/api/videos/",
                 params={"key": key, "q": q[:100], "per_page": 10, "safesearch": "true"},
                 timeout=30)
    r.raise_for_status()
    links = []
    for hit in r.json().get("hits", []):
        vids = hit.get("videos", {})
        # prefer portrait, then a size near 1080 wide
        options = [v for v in (vids.get(s) for s in ("medium", "large", "small")) if v and v.get("url")]
        if not options:
            continue
        options.sort(key=lambda v: (v.get("height", 0) <= v.get("width", 0), abs(v.get("width", 0) - 1080)))
        links.append((options[0].get("height", 0) > options[0].get("width", 0), options[0]["url"]))
    links.sort(key=lambda x: not x[0])  # portrait clips first
    return [u for _, u in links]


def _pexels(q: str, key: str) -> list[str]:
    r = HTTP.get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                 params={"query": q, "orientation": "portrait", "per_page": 8, "size": "medium"},
                 timeout=30)
    r.raise_for_status()
    links = []
    for vid in r.json().get("videos", []):
        files = [f for f in vid.get("video_files", []) if f.get("file_type") == "video/mp4"]
        files.sort(key=lambda f: abs((f.get("width") or 0) - 1080))
        if files:
            links.append(files[0]["link"])
    return links


def fetch_clips(queries: list[str], out_dir: Path, per_query: int = 2) -> list[Path]:
    pix, pex = env("PIXABAY_API_KEY", required=False), env("PEXELS_API_KEY", required=False)
    if not (pix or pex):
        raise RuntimeError("Set PIXABAY_API_KEY (or PEXELS_API_KEY)")
    out_dir.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    seen: set[str] = set()
    for qi, q in enumerate(queries):
        links = _pixabay(q, pix) if pix else _pexels(q, pex)
        got = 0
        for link in links:
            if link in seen or got >= per_query:
                continue
            path = out_dir / f"{qi:02d}_{got}.mp4"
            with HTTP.get(link, stream=True, timeout=120) as dl:
                dl.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in dl.iter_content(1 << 20):
                        f.write(chunk)
            seen.add(link)
            clips.append(path)
            got += 1
        log.info("visuals: '%s' -> %d clips", q, got)
    if not clips:
        raise RuntimeError("No stock clips found")
    return clips
