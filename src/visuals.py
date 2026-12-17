"""Download free portrait stock clips from Pexels."""
from pathlib import Path

from .common import HTTP, env, log


def _best_file(video: dict) -> str | None:
    files = [f for f in video.get("video_files", []) if f.get("file_type") == "video/mp4"]
    portrait = [f for f in files if (f.get("height") or 0) > (f.get("width") or 0)]
    pool = portrait or files
    # closest to 1080 wide without being huge
    pool.sort(key=lambda f: abs((f.get("width") or 0) - 1080))
    return pool[0]["link"] if pool else None


def fetch_clips(queries: list[str], out_dir: Path, per_query: int = 2) -> list[Path]:
    key = env("PEXELS_API_KEY")
    out_dir.mkdir(parents=True, exist_ok=True)
    clips: list[Path] = []
    seen: set[int] = set()
    for qi, q in enumerate(queries):
        r = HTTP.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": key},
            params={"query": q, "orientation": "portrait", "per_page": 8, "size": "medium"},
            timeout=30,
        )
        r.raise_for_status()
        got = 0
        for vid in r.json().get("videos", []):
            if vid["id"] in seen or got >= per_query:
                continue
            link = _best_file(vid)
            if not link:
                continue
            path = out_dir / f"{qi:02d}_{got}.mp4"
            with HTTP.get(link, stream=True, timeout=120) as dl:
                dl.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in dl.iter_content(1 << 20):
                        f.write(chunk)
            seen.add(vid["id"])
            clips.append(path)
            got += 1
        log.info("visuals: '%s' -> %d clips", q, got)
    if not clips:
        raise RuntimeError("No stock clips found")
    return clips
