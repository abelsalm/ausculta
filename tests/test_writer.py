"""Script writer: per-paper calls and the refusal fallback chain (Claude is mocked)."""

import pytest

from ausculta.config import load_podcast, load_profile
from ausculta.llm import LLMError, LLMResult, RefusalError
from ausculta.models import Paper, Pick, Turn
from ausculta.script import writer


def _paper(i):
    pid = f"2612.0000{i}"
    return (Paper(id=pid, title=f"Paper {i}", abstract="Abstract.", url="u"),
            Pick(id=pid, title=f"Paper {i}", relevance=8, why="Because."),
            "Full text. " * 50, "html", [])


def _turns(n_words):
    return [{"speaker": "Maya", "text": " ".join(["word"] * n_words), "tone": ""}]


PLAN = {"context": "C", "idea": "I", "steps": ["S"], "concepts": [{"name": "Notion", "explanation": "E"}], "example": "X", "doubt": "D"}


class FakeCall:
    """Refuses any (paper, attempt) listed in `refuse`; records every call label."""

    def __init__(self, refuse=()):
        self.refuse = set(refuse)
        self.labels = []

    def __call__(self, prompt, *, model, label, **kw):
        self.labels.append((label, model))
        if label in self.refuse:
            raise RefusalError(label)
        if label == "script:wrap":
            data = {"episode_title": "T", "summary": "S", "intro": _turns(100), "outro": _turns(100)}
        elif label.startswith("listen:"):
            data = {"retold": "R", "unclear": [{"turn": 1, "problem": "P"}]}
        elif label.startswith("revise:"):
            data = {"changes": [{"first": 1, "last": 1, "turns": _turns(610)}]}
        else:
            data = {"title": "Seg", "turns": _turns(600), "plan": PLAN, "anchor_key": None}
        return LLMResult(data=data, usage={}, duration_s=0.1)


@pytest.fixture
def cfg():
    c = load_podcast().script
    c.words_per_minute = 150
    c.refusal_fallback_model = "fallback-model"
    return c


def test_all_ok(monkeypatch, cfg):
    fake = FakeCall()
    monkeypatch.setattr(writer, "call", fake)
    script, skipped = writer.write_script(load_profile(), [_paper(1), _paper(2)], cfg, "d", say=lambda *_: None)
    assert skipped == []
    assert [s.title for s in script.segments] == ["Intro", "Seg", "Seg", "Conclusion"]
    assert [l for l, _ in fake.labels] == [
        "script:2612.00001", "listen:2612.00001", "revise:2612.00001",
        "script:2612.00002", "listen:2612.00002", "revise:2612.00002", "script:wrap"]
    assert len(script.segments[1].turns[0].text.split()) == 610      # the correction is used
    assert script.segments[1].concepts == ["Notion"] and script.segments[2].concepts == []


def test_anchor_key_validated(monkeypatch, cfg):
    from ausculta.models import Anchor

    class KeyCall(FakeCall):
        def __call__(self, prompt, *, model, label, **kw):
            res = super().__call__(prompt, model=model, label=label, **kw)
            if "anchor_key" in res.data:
                res.data["anchor_key"] = "AAA" if label.endswith("1") else "NOT-A-CANDIDATE"
            return res

    monkeypatch.setattr(writer, "call", KeyCall())
    anchor = Anchor(paper_id="2612.00001", zotero_key="AAA", title="Lib paper", similarity=0.84)
    p1, p2 = _paper(1), _paper(2)
    p1 = (*p1[:4], [anchor])
    script, _ = writer.write_script(load_profile(), [p1, p2], cfg, "d", say=lambda *_: None)
    keys = {s.paper_id: s.anchor_key for s in script.segments if s.paper_id}
    assert keys == {"2612.00001": "AAA", "2612.00002": None}   # invented key is dropped


def test_refusal_uses_fallback_model(monkeypatch, cfg):
    fake = FakeCall(refuse={"script:2612.00001"})
    monkeypatch.setattr(writer, "call", fake)
    script, skipped = writer.write_script(load_profile(), [_paper(1), _paper(2)], cfg, "d", say=lambda *_: None)
    assert skipped == []
    assert ("script:2612.00001:fallback", "fallback-model") in fake.labels
    assert ("script:2612.00002:fallback", "fallback-model") not in fake.labels


def test_refusal_then_abstract_then_skip(monkeypatch, cfg):
    refuse = {"script:2612.00001", "script:2612.00001:fallback", "script:2612.00001:abstract"}
    fake = FakeCall(refuse=refuse)
    monkeypatch.setattr(writer, "call", fake)
    script, skipped = writer.write_script(load_profile(), [_paper(1), _paper(2)], cfg, "d", say=lambda *_: None)
    assert [p.id for p in skipped] == ["2612.00001"]
    assert [s.paper_id for s in script.segments] == [None, "2612.00002", None]


def test_everything_refused_raises(monkeypatch, cfg):
    refuse = {"script:2612.00001", "script:2612.00001:fallback", "script:2612.00001:abstract"}
    monkeypatch.setattr(writer, "call", FakeCall(refuse=refuse))
    with pytest.raises(LLMError):
        writer.write_script(load_profile(), [_paper(1)], cfg, "d", say=lambda *_: None)


def test_hosts_take_turns_between_papers():
    from ausculta.config import load_podcast
    cfg = load_podcast().script
    a, b, c = (h.name for h in cfg.hosts)
    assert [writer.roles(cfg, i) for i in (1, 2, 3, 4)] == [[a, b, c], [b, c, a], [c, a, b], [a, b, c]]
    cfg.hosts = cfg.hosts[:2]
    assert [writer.roles(cfg, i) for i in (1, 2)] == [[a, b], [b, a]]


def test_failed_clarity_check_keeps_the_segment(monkeypatch, cfg):
    monkeypatch.setattr(writer, "call", FakeCall(refuse={"listen:2612.00001"}))
    script, _ = writer.write_script(load_profile(), [_paper(1), _paper(2)], cfg, "d", say=lambda *_: None)
    assert len(script.segments[1].turns[0].text.split()) == 600


def test_share_minutes(cfg):
    share = lambda scores, text=None: [round(m, 1) for m in writer.share_minutes(
        scores, text or [True] * len(scores), cfg)]
    assert share([9, 9, 9]) == [6, 6, 6]
    assert share([9, 7, 5]) == [9, 6, 3]
    assert share([9, 8, 3]) == [8.2, 6.8, 3]          # never under 3 minutes
    assert share([9, 9, 9], [True, False, True]) == [6.8, 4.5, 6.8]   # only an abstract: short
    assert share([8, 6, 6], [False, False, True]) == [4.5, 4.5, 9]
    assert share([2, 2, 2]) == [6, 6, 6]
    assert share([8]) == [18]


def test_apply_changes():
    turns = [Turn(speaker="Maya", text=str(i)) for i in range(1, 6)]
    new = lambda t: [{"speaker": "Leo", "text": t, "tone": ""}]
    out = writer.apply_changes(turns, [
        {"first": 2, "last": 3, "turns": new("a") + new("b") + new("c")},
        {"first": 5, "last": 5, "turns": new("z")},
        {"first": 3, "last": 4, "turns": new("overlap")},
        {"first": 0, "last": 1, "turns": new("bad")}, {"first": 1, "last": 9, "turns": new("bad")}])
    texts = [t.text for t in out]
    assert texts in (["1", "a", "b", "c", "4", "z"], ["1", "2", "overlap", "z"])


def test_a_short_segment_is_tried_again_and_never_stops_the_episode(monkeypatch, cfg):
    long, tried = FakeCall(), []

    def fake(prompt, **kw):
        res = long(prompt, **kw)
        if kw["label"].startswith("script:2612.00001"):
            tried.append(kw["label"])
            if always or len(tried) == 1:
                for t in res.data["turns"]:
                    t["text"] = "trop court"
        return res

    monkeypatch.setattr(writer, "call", fake)
    for always, attempts in ((False, 2), (True, 3)):
        tried.clear()
        script, skipped = writer.write_script(load_profile(), [_paper(1), _paper(2)], cfg, "d",
                                              say=lambda *_: None)
        assert len(tried) == attempts and not skipped
        assert [s.paper_id for s in script.segments] == [None, "2612.00001", "2612.00002", None]
