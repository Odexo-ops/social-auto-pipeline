"""Publish a Reel to a Facebook Page (Graph API, resumable upload)."""
from pathlib import Path

from ..common import HTTP, env, log


def post_reel(video: Path, caption: str, api_version: str) -> str:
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

    fin = HTTP.post(base, data={"upload_phase": "finish", "video_id": video_id,
                                "video_state": "PUBLISHED", "description": caption,
                                "access_token": token}, timeout=120)
    fin.raise_for_status()
    log.info("facebook: reel published, video_id=%s", video_id)
    return video_id
