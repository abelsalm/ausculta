import json
from datetime import datetime, timezone

from ausculta import publish as pub
from ausculta.config import load_podcast


def _episode(tmp_path, day="2026-12-14"):
    ep = tmp_path / day
    ep.mkdir()
    w = lambda name, obj: (ep / name).write_text(json.dumps(obj))
    (ep / "episode.mp3").write_bytes(b"audio one")
    w("episode.json", {"episode": day, "podcast": "Ausculta Daily", "title": "T", "summary": "S",
                       "duration_s": 1000.0,
                       "papers": [{"id": "2612.00001", "source": "arxiv", "title": "P", "why": "W",
                                   "url": "https://arxiv.org/abs/2612.00001", "pdf_url": None,
                                   "authors": ["A B"], "zotero_anchor": None}]})
    w("chapters.json", [{"title": "Intro", "paper_id": None, "start_s": 0.0},
                        {"title": "P", "paper_id": "2612.00001", "start_s": 30.0}])
    w("ranked.json", {"picks": [], "scores": {}, "top": [
        {"id": "2612.00001", "title": "P", "score": 9, "picked": True, "summary": "s", "reason": "r"},
        {"id": "10.1101/x", "title": "Q", "score": 6, "picked": False, "summary": "s", "reason": "r"}]})
    w("filtered.json", [{"id": "2612.00001", "url": "https://arxiv.org/abs/2612.00001", "source": "arxiv"},
                        {"id": "10.1101/x", "url": "https://doi.org/10.1101/x", "source": "biorxiv"}])
    w("script.json", {"episode_title": "T", "summary": "S", "segments": [
        {"title": "Intro", "paper_id": None, "turns": [
            {"speaker": "Maya", "text": "This *is* about {Tkačik|/tkˈɑʧɪk/}."}]}]})
    return ep


def test_entry_matches_app_contract(tmp_path):
    cfg = load_podcast()
    e = pub.episode_entry(_episode(tmp_path), cfg, "https://example.org/rel/")
    assert e["podcast"] == cfg.id
    assert e["audio_url"] == "https://example.org/rel/episode.mp3"
    assert e["transcript_url"] == "https://example.org/rel/transcript.json"
    assert [c["start_s"] for c in e["chapters"]] == [0.0, 30.0]
    assert e["top10"][1] | {} == {"id": "10.1101/x", "title": "Q", "score": 6, "picked": False,
                                  "summary": "s", "reason": "r", "url": "https://doi.org/10.1101/x",
                                  "source": "biorxiv"}


def test_transcript_drops_markup(tmp_path):
    t = pub.transcript(_episode(tmp_path))
    assert t["segments"][0]["turns"][0]["text"] == "This is about Tkačik."


def test_merge_feed_replaces_and_sorts():
    pod = {"id": "phd", "name": "Spatial biology", "frequency": "daily", "order": 0, "collapsed": False}
    econ = {"id": "eco", "name": "Economics", "frequency": "weekly", "order": 1, "collapsed": True}
    now = datetime(2026, 12, 14, tzinfo=timezone.utc)
    feed = pub.merge_feed(None, {"podcast": "eco", "episode": "2026-12-10", "title": "e"}, econ, now)
    feed = pub.merge_feed(feed, {"podcast": "phd", "episode": "2026-12-13", "title": "old"}, pod, now)
    feed = pub.merge_feed(feed, {"podcast": "phd", "episode": "2026-12-14", "title": "new"}, pod, now)
    feed = pub.merge_feed(feed, {"podcast": "phd", "episode": "2026-12-13", "title": "redo"}, pod, now)
    assert [p["id"] for p in feed["podcasts"]] == ["phd", "eco"]
    assert [(e["podcast"], e["episode"], e["title"]) for e in feed["episodes"]] == [
        ("phd", "2026-12-14", "new"), ("phd", "2026-12-13", "redo"), ("eco", "2026-12-10", "e")]
    assert feed["updated"].startswith("2026-12-14")


def test_publish_writes_files(tmp_path):
    ep = _episode(tmp_path)
    feed = tmp_path / "feed" / "feed.json"
    pub.publish(ep, load_podcast(), "https://example.org", feed)
    assert (ep / "publish" / "entry.json").exists() and (ep / "publish" / "transcript.json").exists()
    assert len(json.loads(feed.read_text())["episodes"]) == 1
    pub.publish(ep, load_podcast(), "https://example.org", feed)  # same episode again: replaced
    assert len(json.loads(feed.read_text())["episodes"]) == 1


def test_audio_version_follows_the_audio(tmp_path):
    ep, cfg = _episode(tmp_path), load_podcast()
    one = pub.episode_entry(ep, cfg, "https://x")["audio_version"]
    assert one == pub.episode_entry(ep, cfg, "https://x")["audio_version"]
    (ep / "episode.mp3").write_bytes(b"audio two")
    assert one != pub.episode_entry(ep, cfg, "https://x")["audio_version"]


def test_merge_feed_orders_several_episodes_a_day():
    pod = {"id": "phd", "name": "S", "order": 0}
    feed = None
    for e in ("2026-12-14", "2026-12-14-10", "2026-12-14-2", "2026-12-13"):
        feed = pub.merge_feed(feed, {"podcast": "phd", "episode": e, "title": e}, pod)
    assert [e["episode"] for e in feed["episodes"]] == [
        "2026-12-14-10", "2026-12-14-2", "2026-12-14", "2026-12-13"]
