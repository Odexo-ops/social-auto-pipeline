"""Offline tests. All headlines, characters and events here are invented."""
import copy
import time
from email.utils import formatdate

import pytest

from src import soaps, stats
from src.common import SkipRun, load_config

ITEMS = [{"id": 0, "show": "Emmerdale", "title": "Emmerdale's Test Person sells the farm", "summary": "", "source": "A", "hours_old": 1},
         {"id": 1, "show": "Emmerdale", "title": "Farm sale shocks Emmerdale village", "summary": "", "source": "B", "hours_old": 2},
         {"id": 2, "show": "EastEnders", "title": "EastEnders cafe reopens", "summary": "", "source": "A", "hours_old": 2}]
GOOD = {
    "topic": "Test Person sells the farm", "show": "Emmerdale", "about": "storyline", "item_ids": [0, 1],
    "hook_text": "Is the farm really gone?",
    "scenes": [
        {"say": "Test Person has just sold the farm in Emmerdale. And nobody in the family was told.", "card": "The farm is SOLD"},
        {"say": "The sale has stunned the village, and the buyer is still a mystery.", "card": "Who is the mystery buyer?"},
        {"say": "The family now has one week to stop the deal or pack up.", "card": "One week to stop it"},
        {"say": "So was selling up the right move, or a total betrayal?", "card": "Right move or betrayal?"}],
    "poll": ["Right move", "Betrayal"],
    "youtube": {"title": "Emmerdale: the farm is sold", "description": "A story.\n\n#emmerdale", "tags": ["emmerdale"]},
    "facebook": {"caption": "Right or wrong? #emmerdale"}, "tiktok": {"caption": "Sold! #emmerdale"}}


def fake(monkeypatch, answers):
    prompts = []
    monkeypatch.setattr(soaps, "collect", lambda cfg: ITEMS)
    monkeypatch.setattr(soaps, "ask_json", lambda m, p: prompts.append(p) or copy.deepcopy(answers.pop(0)))
    return prompts


def test_feed_keeps_only_recent_items_about_our_shows():
    now, old = formatdate(time.time() - 3600), formatdate(time.time() - 9e5)
    row = "<item><title>{}</title><description>&lt;p&gt;x&lt;/p&gt;</description><pubDate>{}</pubDate></item>"
    xml = "<rss><channel>" + row.format("EastEnders news", now) + row.format("EastEnders old", old) + \
          row.format("Football", now) + "<item><title>EastEnders undated</title></item></channel></rss>"
    got = soaps.parse_feed(xml.encode(), "S", ["EastEnders"], 36)
    assert [(g["title"], g["summary"]) for g in got] == [("EastEnders news", "x")]


def test_unsupported_claim_is_sent_back_then_accepted(monkeypatch):
    prompts = fake(monkeypatch, [GOOD, {"unsupported": ["one week"]}, GOOD, {"unsupported": []}])
    pkg = soaps.make(load_config(), [], [], {}, "I would never sell.")
    assert "one week" in prompts[2]
    assert pkg["sources"] == ["A", "B"] and "Sources: A, B" in pkg["youtube"]["description"]
    assert pkg["scenes"][-2]["opinion"] and "I would never sell." in pkg["script"]


def test_skips_when_nothing_passes(monkeypatch):
    fake(monkeypatch, [GOOD, {"unsupported": ["x"]}] * 6)
    with pytest.raises(SkipRun):
        soaps.make(load_config(), [], [], {})


@pytest.mark.parametrize("change, message", [
    ({"about": "real_person", "item_ids": [0]}, "2 different sources"),
    ({"item_ids": [0, 2]}, "chosen show"), ({"item_ids": [9]}, "not in the headlines"),
    ({"poll": ["Yes"]}, "poll"), ({"scenes": GOOD["scenes"][:2]}, "3 or 4 scenes")])
def test_bad_packages_are_rejected(change, message):
    assert soaps.problems(GOOD, ITEMS) == []
    assert message in " ".join(soaps.problems({**GOOD, **change}, ITEMS))


def test_missing_caption_is_filled():
    pkg = {k: v for k, v in GOOD.items() if k != "tiktok"}
    soaps.fill_captions(pkg)
    assert soaps.problems(pkg, ITEMS) == [] and "#Emmerdale" in pkg["tiktok"]["caption"]


def test_stats_need_enough_videos(monkeypatch):
    monkeypatch.setenv("YOUTUBE_API_KEY", "x")
    assert stats.performance([{"mode": "soaps", "ts": 1, "results": {"youtube": "ok a"}}], "soaps") == {}
