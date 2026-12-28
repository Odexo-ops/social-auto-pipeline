from datetime import datetime, timezone
from pathlib import Path

from src.publish import facebook, tiktok_buffer
from src.schedule import publish_time

LONDON = "Europe/London"
WHEN = datetime(2026, 12, 28, 18, 0, tzinfo=timezone.utc)


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_slots_follow_uk_clock_changes():
    assert publish_time("18:00", LONDON, utc(2026, 12, 28, 12)) == WHEN
    assert publish_time("18:00", LONDON, utc(2027, 7, 1, 12)) == utc(2027, 7, 1, 17)


def test_late_run_publishes_now():
    assert publish_time("12:00", LONDON, utc(2026, 12, 28, 11, 50)) is None
    assert publish_time("12:00", LONDON, utc(2026, 12, 28, 15)) is None
    assert publish_time("now", LONDON) is None


class Reply:
    def __init__(self, code):
        self.status_code, self.ok, self.text = code, code < 400, ""

    def raise_for_status(self):
        if not self.ok:
            raise RuntimeError(self.status_code)

    def json(self):
        return {"video_id": "v1"}


def run_facebook(monkeypatch, tmp_path, codes):
    sent = []
    monkeypatch.setattr(facebook, "env", lambda n: "x")
    monkeypatch.setattr(facebook.HTTP, "post", lambda url, **k: sent.append(k["data"]) or Reply(codes.pop(0)))
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    facebook.post_reel(video, "c", "v27.0", WHEN)
    return [d.get("video_state") for d in sent if isinstance(d, dict)][1:]


def test_facebook_schedules_and_falls_back_only_when_refused(monkeypatch, tmp_path):
    assert run_facebook(monkeypatch, tmp_path, [200, 200, 200]) == ["SCHEDULED"]
    assert run_facebook(monkeypatch, tmp_path, [200, 200, 400, 200]) == ["SCHEDULED", "PUBLISHED"]


def test_buffer_gets_due_time(monkeypatch):
    seen = []
    monkeypatch.setattr(tiktok_buffer, "env", lambda n: "x")
    monkeypatch.setattr(tiktok_buffer, "_org_and_channel", lambda k: ("o", "c"))
    monkeypatch.setattr(tiktok_buffer, "_upload", lambda *a: "asset")
    monkeypatch.setattr(tiktok_buffer, "_gql", lambda k, q, v: seen.append(v["input"]) or {
        "createPost": {"__typename": "PostActionSuccess", "post": {"id": "p"}}})
    assert tiktok_buffer.post(Path("v"), "c", "t", WHEN) == "p"
    assert seen[0]["mode"] == "customScheduled" and seen[0]["dueAt"] == "2026-12-28T18:00:00.000Z"
