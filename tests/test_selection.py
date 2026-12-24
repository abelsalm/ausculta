"""Filter by closest library papers and topics, reranking by topic, ratings, concept memory."""

import json

import numpy as np
import pytest

from ausculta import history, ratings
from ausculta.config import FilterCfg, Profile, RerankCfg, Topic
from ausculta.llm import LLMResult
from ausculta.models import Paper, ScoredPaper
from ausculta.rank import embed, rerank


def _unit(*v):
    v = np.array(v, dtype=np.float32)
    return v / np.linalg.norm(v)


def _papers(n):
    return [Paper(id=f"p{i}", title=f"T{i}", abstract="First. Second. Third.", url="u") for i in range(n)]


def test_filter_uses_closest_library_papers_and_topics(monkeypatch):
    # Two far-apart interests (x and y); p0 is right on y, p1 lies between the two, p2 is on a topic (z).
    vecs = {"p0": _unit(0, 1, 0), "p1": _unit(1, 1, 0), "p2": _unit(0, 0, 1), "p3": _unit(-1, -1, 0)}
    library = np.stack([_unit(1, 0, 0)] * 3 + [_unit(0, 1, 0)] * 3)
    monkeypatch.setattr(embed, "embed_papers", lambda ps, *a: np.stack([vecs[p.id] for p in ps]))
    monkeypatch.setattr(embed, "embed_texts", lambda ts, cfg: np.stack([_unit(0, 0, 1)] * len(ts)))
    monkeypatch.setattr(embed, "TOPIC_LIBRARY", 0)      # the topic is its description only
    profile = Profile(interests="i", categories=[], topics=[Topic(name="Z", description="z")])
    kept = embed.score(_papers(4), profile, library, FilterCfg(keep_top=2, per_topic=1))
    assert [p.id for p in kept] == ["p0", "p2"]         # one best overall, one from the topic
    everything = embed.score(_papers(4), profile, library, FilterCfg(keep_top=10, per_topic=1))
    assert len(everything) == 4 and everything[0].id == "p0"


def test_rerank_topics_and_always_three_papers(monkeypatch):
    profile = Profile(interests="i", categories=[], topics=[Topic(name="A", description="a"),
                                                            Topic(name="B", description="b")])
    cands = [ScoredPaper(**p.model_dump(), score=.5) for p in _papers(5)]
    data = {"scores": [{"n": 1, "topics": [2, 9], "score": 7}, {"n": 2, "topics": [8, 1], "score": 9},
                       {"n": 3, "topics": [1, 2], "score": 6}, {"n": 4, "topics": [0, 0], "score": 1}],
            "picks": [{"n": 1, "why": "parce que"}], "top": [{"n": 3, "summary": "Résumé.", "reason": "R"}]}
    seen = {}

    def fake(prompt, **kw):
        seen.update(prompt=prompt, **kw)
        return LLMResult(data=data, usage={}, duration_s=0)

    monkeypatch.setattr(rerank, "call", fake)
    rated = [{"id": "x", "title": "Loved paper", "rating": "under", "score": 4.0, "date": "2026-12-20"}]
    picks, scores, top, _ = rerank.rerank(profile, cands, RerankCfg(pick=3), rated)
    assert [p.id for p in picks] == ["p1", "p0", "p2"]       # completed, and the most relevant first
    assert picks[1].why == "parce que" and picks[2].why == "Résumé."
    assert {t.id: t.topic for t in top}["p0"] == "B" and {t.id: t.topic for t in top}["p2"] is None
    assert "UNDERRATED (scored 4/10): Loved paper" in seen["prompt"]
    assert seen["schema"]["properties"]["scores"]["items"]["properties"]["topics"]["minItems"] == 2


FEED = {"episodes": [{"episode": "2026-12-24", "top10": [{"id": "a", "title": "A", "score": 6.5}]},
                     {"episode": "2026-12-23", "top10": [{"id": "b", "title": "B", "score": 3}]},
                     {"episode": "2026-12-22"}]}


def test_ratings_merge():
    r = ratings.merge([], {"a": "under", "b": "over", "unknown": "under"}, FEED, "2026-12-24")
    assert {(x["id"], x["rating"], x["title"]) for x in r} == {("a", "under", "A"), ("b", "over", "B")}
    r = ratings.merge(r, {"a": None, "b": "over"}, FEED, "2026-12-25")
    assert [(x["id"], x["date"]) for x in r] == [("b", "2026-12-24")]    # sent again: unchanged
    with pytest.raises(ValueError):
        ratings.merge([], {"a": "$(rm)"}, FEED, "2026-12-24")


def test_ratings_command(tmp_path, monkeypatch):
    (tmp_path / "feed.json").write_text(json.dumps(FEED))
    monkeypatch.setenv("CHANGES", '{"a": "over"}')
    monkeypatch.setattr("sys.argv", ["x", "--feed", str(tmp_path / "feed.json"), "--file", str(tmp_path / "r.json")])
    ratings.main()
    assert ratings.load(tmp_path / "r.json")[0]["rating"] == "over"


def test_known_concepts_most_recent_first_and_earlier_only():
    es = []
    for day, c in (("2026-12-20", ["a", "b"]), ("2026-12-21", ["b", "c"]), ("2026-12-23", ["d"])):
        es = history.add(es, history.entry("phd", day, "t", [], [], c))
    assert history.known_concepts(es, "phd", "2026-12-22") == ["b", "c", "a"]
    assert history.known_concepts(es, "other", "2026-12-22") == []
