"""Episode ids (several a day), what a run should make, and papers already shown."""

import json
import subprocess
import sys

import pytest

from ausculta import episodes, history
from ausculta.store import Store

DAY = "2026-12-15"


def test_next_id():
    assert episodes.next_id(DAY, ["2026-12-14", "2026-12-14-2"]) == DAY
    assert episodes.next_id(DAY, [DAY]) == f"{DAY}-2"
    assert episodes.next_id(DAY, [DAY, f"{DAY}-9", f"{DAY}-10"]) == f"{DAY}-11"


@pytest.mark.parametrize("bad", ["", "today", "2026-13-01", "2026-12-14-1", "2026-12-14-0", "2026-12-14;ls"])
def test_bad_ids(bad):
    with pytest.raises(ValueError):
        episodes.parse(bad)


def test_plan():
    assert episodes.plan(DAY, []) == (DAY, False)
    assert episodes.plan(DAY, [], only_if_missing=True) == (DAY, False)
    assert episodes.plan(DAY, [DAY], only_if_missing=True)[1] is True
    assert episodes.plan(DAY, [DAY]) == (f"{DAY}-2", False)            # the app's button
    assert episodes.plan(DAY, [DAY], asked=DAY) == (DAY, False)        # explicit: replaced


def test_command_line_output(tmp_path):
    feed = tmp_path / "feed.json"
    feed.write_text(json.dumps({"episodes": [{"podcast": "phd", "episode": DAY},
                                             {"podcast": "eco", "episode": f"{DAY}-2"}]}))
    out = subprocess.run([sys.executable, "-m", "ausculta.episodes", "--podcast", "phd", "--feed", str(feed),
                          "--day", DAY], capture_output=True, text=True, check=True).stdout
    assert out == f"episode={DAY}-2\nskip=false\n"


def _entry(episode, picked, top10, podcast="phd"):
    p = lambda ids: [{"id": i, "title": i.upper(), "score": 1} for i in ids]
    return history.entry(podcast, episode, "T", p(picked), p(top10))


def test_shown_ids():
    h = []
    for e in (_entry("2026-12-14", "a", "abc"), _entry(DAY, "d", "def"), _entry(DAY, "z", "z", "eco")):
        h = history.add(h, e)
    # all past picks + the whole top 10 of the same day, but not yesterday's runners-up
    assert history.shown_ids(h, "phd", f"{DAY}-2") == set("adef")
    assert history.shown_ids(h, "phd", "2026-12-16") == set("ad")
    assert history.shown_ids(h, "phd", DAY) == {"a"}                   # remaking an episode


def test_history_file_and_rebuild_from_feed(tmp_path):
    path = tmp_path / "history.json"
    assert history.load(path) == []
    feed = {"episodes": [{"podcast": "phd", "episode": DAY, "title": "T",
                          "papers": [{"id": "a", "title": "A", "why": "w"}],
                          "top10": [{"id": "a", "title": "A"}, {"id": "b", "title": "B"}]}]}
    history.save(history.from_feed(feed), path)
    assert history.shown_ids(history.load(path), "phd", f"{DAY}-2") == {"a", "b"}


def test_featured_except_the_episode_being_remade(tmp_path):
    s = Store(tmp_path / "s.sqlite")
    s.mark_featured(["a"], "2026-12-14")
    s.mark_featured(["b"], DAY)
    assert s.featured_ids() == {"a", "b"}
    assert s.featured_ids(except_episode=DAY) == {"a"}
