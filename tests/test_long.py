"""Offline tests for long mode. The sample package's stories are invented."""
import copy
import json
import time

import pytest

from src import long_video, longform, qa
from src.common import ROOT, SkipRun, load_config

CFG = load_config()
SAMPLE = json.loads((ROOT / "tools" / "sample_long.json").read_text(encoding="utf-8"))
PICKS = [{"show": s, "about": "storyline", "label": "x", "sources": [{"source": "A", "title": "t", "summary": "", "article": ""}]}
         for s in ("EastEnders", "EastEnders", "Emmerdale", "Coronation Street")]


def cfg(**long):
    c = copy.deepcopy(CFG)
    c["long"].update({"min_stories": 4, "target_words": 360, **long})
    return c


def test_sample_package_passes():
    assert longform.problems(SAMPLE, PICKS, cfg()) == []


@pytest.mark.parametrize("path, value, message", [
    (("segments", 0, "stories", 0, "scenes", 0, "visual", "type"), "points", "must be a headline"),
    (("segments", 0, "stories", 0, "scenes", 1, "visual", "type"), "headline", "same visual type twice"),
    (("segments", 0, "stories", 0, "scenes", 1, "visual", "role"), "HERO", "CHARACTER or ACTOR"),
    (("segments", 0, "stories", 0, "scenes", 2, "visual", "items"), ["one"], "list of 2-3"),
    (("segments", 0, "stories", 0, "pick"), 2, "not EastEnders"),
    (("segments", 0, "stories", 1, "pick"), 0, "used twice"),
    (("outro", "poll"), ["only one"], "outro.poll"),
    (("segments", 1, "show"), "Neighbours", "show must be one of"),
])
def test_bad_packages_are_rejected(path, value, message):
    pkg = copy.deepcopy(SAMPLE)
    node = pkg
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    assert message in " ".join(longform.problems(pkg, PICKS, cfg()))


def test_length_and_story_count_are_checked():
    assert "words" in " ".join(longform.problems(SAMPLE, PICKS, cfg(target_words=1250)))
    assert "at least 6" in " ".join(longform.problems(SAMPLE, PICKS, cfg(min_stories=6)))


def test_due_every_two_days():
    now = time.time()
    assert longform.due([], 44)
    assert not longform.due([{"mode": "long", "ts": now - 20 * 3600}], 44)
    assert longform.due([{"mode": "long", "ts": now - 45 * 3600}, {"mode": "soaps", "ts": now}], 44)


def test_unsupported_claims_are_sent_back(monkeypatch):
    items = [{"id": i, "show": p["show"], "title": "t", "summary": "", "source": "A", "hours_old": 1, "link": ""}
             for i, p in enumerate(PICKS)]
    answers = [{"stories": [{"show": p["show"], "item_ids": [i], "about": "storyline", "label": "x"} for i, p in enumerate(PICKS)]},
               SAMPLE, {"unsupported": ["the two weeks deadline"]}, SAMPLE, {"unsupported": []}]
    prompts = []
    monkeypatch.setattr(longform, "collect", lambda c, **k: items)
    monkeypatch.setattr(longform.articles, "fetch", lambda url, n: "")
    monkeypatch.setattr(longform, "ask_json", lambda m, p, **k: prompts.append(p) or copy.deepcopy(answers.pop(0)))
    pkg = longform.make(cfg(), [])
    assert "two weeks deadline" in prompts[3]
    assert pkg["mode"] == "long" and len(pkg["stories"]) == 4 and pkg["youtube"]["sources"] == ["A"]


def test_skips_with_too_few_stories(monkeypatch):
    monkeypatch.setattr(longform, "collect", lambda c, **k: [])
    with pytest.raises(SkipRun):
        longform.make(cfg(), [])


def test_caption_groups_do_not_overlap():
    words = [(f"w{i}{'.' if i % 5 == 4 else ''}", i * 0.3, i * 0.3 + 0.25) for i in range(30)]
    groups = long_video.caption_groups(words)
    assert sum(len(g["w"]) for g in groups) == 30
    assert all(a["e"] <= b["s"] for a, b in zip(groups, groups[1:]))
    assert all(len(g["w"]) <= 7 for g in groups)


def test_placeholder_text_is_caught():
    pkg = copy.deepcopy(SAMPLE)
    assert qa.text_problems(pkg) == []
    pkg["segments"][0]["stories"][0]["scenes"][0]["visual"]["text"] = "undefined"
    assert qa.text_problems(pkg)
