"""Post to TikTok through Buffer's API (free plan includes API access and TikTok).

Buffer's TikTok app is already approved by TikTok, so videos go public without our
own TikTok API audit. Flow: upload the file to Buffer's media service -> createPost
on the TikTok channel with mode shareNow.
Docs: https://developers.buffer.com/guides/hosting-media.html
"""
import base64
import time
from datetime import datetime
from pathlib import Path

from ..common import HTTP, env, log

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"


def _gql(key: str, query: str, variables: dict | None = None) -> dict:
    r = HTTP.post(API, json={"query": query, "variables": variables or {}},
                  headers={"Authorization": f"Bearer {key}"}, timeout=60)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(f"Buffer GraphQL error: {body['errors']}")
    return body["data"]


def _org_and_channel(key: str) -> tuple[str, str]:
    data = _gql(key, "query { account { organizations { id name } } }")
    orgs = data["account"]["organizations"]
    for org in orgs:
        chans = _gql(key, """query($org: OrganizationId!) {
            channels(input: {organizationId: $org}) { id service name } }""", {"org": org["id"]})["channels"]
        for c in chans:
            if str(c["service"]).lower() == "tiktok":
                return org["id"], c["id"]
    raise RuntimeError("No TikTok channel connected in Buffer")


def _upload(key: str, org: str, video: Path) -> str:
    data = video.read_bytes()
    meta = ",".join(f"{k} {base64.b64encode(v.encode()).decode()}"
                    for k, v in (("filename", video.name), ("organizationId", org)))
    r = HTTP.post(UPLOADS, data=data, timeout=300, headers={
        "Authorization": f"Bearer {key}",
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Upload-Length": str(len(data)),
        "Upload-Metadata": meta,
    })
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Buffer upload failed {r.status_code}: {r.text[:300]}")
    asset = r.json()
    asset_id = asset["id"]
    # wait until processed
    delay = 5
    for _ in range(8):
        if asset.get("status") == "ready":
            return asset_id
        time.sleep(delay)
        delay = min(delay * 2, 60)
        q = _gql(key, """query($org: OrganizationId!, $ids: [AssetId!]) {
            assets(input: {organizationId: $org, ids: $ids}) { id status } }""",
                 {"org": org, "ids": [asset_id]})
        items = q.get("assets") or []
        asset = items[0] if items else asset
    if asset.get("status") != "ready":
        raise RuntimeError(f"Buffer asset not ready: {asset}")
    return asset_id


CREATE = """mutation($input: CreatePostInput!) {
  createPost(input: $input) { __typename ... on PostActionSuccess { post { id } }
    ... on MutationError { message } }
}"""


def post(video: Path, caption: str, title: str, when: datetime | None = None) -> str:
    key = env("BUFFER_API_KEY")
    org, channel = _org_and_channel(key)
    asset_id = _upload(key, org, video)
    base = {
        "channelId": channel,
        "text": caption[:2200],
        "schedulingType": "automatic",
        "mode": "shareNow",
        "needsApproval": False,
        "assets": [{"video": {"id": asset_id, "metadata": {"thumbnailOffset": 1000}}}],
    }
    if when:
        base.update(mode="customScheduled", dueAt=when.strftime("%Y-%m-%dT%H:%M:%S.000Z"))
    # Disclose AI involvement (AI voice/script) as TikTok asks; retry without if the field is rejected.
    attempts = [dict(base, metadata={"tiktok": {"title": title[:90], "isAiGenerated": True}}), base]
    last = None
    for inp in attempts:
        try:
            res = _gql(key, CREATE, {"input": inp})["createPost"]
            if res.get("__typename") == "PostActionSuccess":
                pid = res["post"]["id"]
                log.info("tiktok(buffer): post created %s (%s)", pid, when or "now")
                return pid
            last = res
        except RuntimeError as e:
            last = e
            log.warning("tiktok(buffer): createPost attempt failed: %s", str(e)[:300])
    raise RuntimeError(f"Buffer createPost failed: {last}")
