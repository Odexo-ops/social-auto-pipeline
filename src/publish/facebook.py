"""Publish a Reel to a Facebook Page (Graph API, resumable upload)."""
from datetime import datetime
from pathlib import Path

from ..common import HTTP, env, log


def post_video(video: Path, title: str, description: str, api_version: str, when: datetime | None = None,
               thumb: Path | None = None) -> str:
    """A normal (long) Page video, scheduled when `when` is given. Long videos can earn from in-stream ads."""
    page_id, token = env("FB_PAGE_ID"), env("FB_PAGE_TOKEN")
    url = f"https://graph-video.facebook.com/{api_version}/{page_id}/videos"
    data = {"title": title[:250], "description": description, "access_token": token}
    if when:
        data.update(published="false", scheduled_publish_time=str(int(when.timestamp())))
    files = {"source": (video.name, video.open("rb"), "video/mp4")}
    if thumb:
        files["thumb"] = (thumb.name, thumb.open("rb"), "image/jpeg")
    try:
        r = HTTP.post(url, data=data, files=files, timeout=1800)
    finally:
        for f in files.values():
            f[1].close()
    if not r.ok:
        raise RuntimeError(f"facebook video upload {r.status_code}: {r.text[:300]}")
    vid = r.json().get("id", "")
    log.info("facebook: video %s %s", "scheduled for %s" % when if when else "published", vid)
    return vid


def post_reel(video: Path, caption: str, api_version: str, when: datetime | None = None) -> str:
    page_id, token = env("FB_PAGE_ID"), env("FB_PAGE_TOKEN")
    base = f"https://graph.facebook.com/{api_version}/{page_id}/video_reels"

    start = HTTP.post(base, data={"upload_phase": "start", "access_token": token}, timeout=60)
    start.raise_for_status()
    video_id = start.json()["video_id"]

    data = video.read_bytes()
    up = HTTP.post(
        f"https://rupload.facebook.com/video-upload/{api_version}/{video_id}",
        headers={"Authorization": f"OAuth {token}", "offset": "0", "file_size": str(len(data))},
        data=data, timeout=600,
    )
    up.raise_for_status()

    finish = {"upload_phase": "finish", "video_id": video_id, "description": caption, "access_token": token}
    if when:
        fin = HTTP.post(base, data={**finish, "video_state": "SCHEDULED",
                                    "scheduled_publish_time": int(when.timestamp())}, timeout=120)
        if fin.ok:
            log.info("facebook: reel scheduled for %s, video_id=%s", when, video_id)
            return video_id
        if fin.status_code >= 500:
            fin.raise_for_status()  # unclear whether it was accepted; do not risk a double post
        log.warning("facebook refused the schedule (%s), publishing now: %s", fin.status_code, fin.text[:300])
    fin = HTTP.post(base, data={**finish, "video_state": "PUBLISHED"}, timeout=120)
    fin.raise_for_status()
    log.info("facebook: reel published, video_id=%s", video_id)
    return video_id
