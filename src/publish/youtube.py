"""Upload to YouTube with the Data API.
NOTE: until your Google Cloud project passes YouTube's API audit, YouTube locks
these uploads to private. Apply here: https://support.google.com/youtube/contact/yt_api_form
"""
from datetime import datetime
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from ..common import env, log


def _plain(text: str) -> str:
    """YouTube rejects uploads whose title or description contains angle brackets."""
    return text.replace("<", "").replace(">", "")


def set_thumbnail(video_id: str, image: Path) -> None:
    """Custom thumbnails need a phone-verified channel; a failure here never undoes the upload."""
    yt = build("youtube", "v3", credentials=_creds(), cache_discovery=False)
    yt.thumbnails().set(videoId=video_id, media_body=MediaFileUpload(str(image), mimetype="image/jpeg")).execute()
    log.info("youtube: thumbnail set for %s", video_id)


def _creds() -> Credentials:
    return Credentials(token=None, refresh_token=env("YOUTUBE_REFRESH_TOKEN"), client_id=env("YOUTUBE_CLIENT_ID"),
                       client_secret=env("YOUTUBE_CLIENT_SECRET"), token_uri="https://oauth2.googleapis.com/token",
                       scopes=["https://www.googleapis.com/auth/youtube.upload"])


def upload(video: Path, meta: dict, privacy: str, category_id: str = "24",
           when: datetime | None = None) -> str:
    cid = env("YOUTUBE_CLIENT_ID")
    # The client ID is not a secret; logging its shape helps spot a wrong paste.
    log.info("youtube: client id %s...%s (len %d, looks valid: %s)", cid[:6], cid[-27:], len(cid),
             cid.endswith(".apps.googleusercontent.com"))
    creds = Credentials(
        token=None,
        refresh_token=env("YOUTUBE_REFRESH_TOKEN"),
        client_id=cid,
        client_secret=env("YOUTUBE_CLIENT_SECRET"),
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    body = {
        "snippet": {
            "title": _plain(meta["title"])[:100],
            "description": _plain(meta.get("description", "")),
            "tags": meta.get("tags", [])[:15],
            "categoryId": category_id,  # 24 = Entertainment, 28 = Science & Technology
            "defaultLanguage": "en",
            "defaultAudioLanguage": "en",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
            # AI voice + stock footage of real events is not "realistic synthetic" by default,
            # but set True if you ever generate realistic people/events.
            "containsSyntheticMedia": False,
        },
    }
    if when:  # YouTube makes the video public at publishAt; it must be private until then
        body["status"].update(privacyStatus="private", publishAt=when.strftime("%Y-%m-%dT%H:%M:%SZ"))
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), chunksize=-1, resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    log.info("youtube: uploaded id=%s", resp["id"])
    return resp["id"]
