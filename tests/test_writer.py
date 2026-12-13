"""Script writer: per-paper calls and the refusal fallback chain (Claude is mocked)."""

import pytest

from ausculta.config import load_podcast, load_profile
from ausculta.llm import LLMError, LLMResult, RefusalError
from ausculta.models import Paper, Pick
from ausculta.script import writer


def _paper(i):
    pid = f"2612.0000{i}"
    return (Paper(id=pid, title=f"Paper {i}", abstract="Abstract.", url="u"),
            Pick(id=pid, title=f"Paper {i}", relevance=8, why="Because."),
            "Full text. " * 50, "html", [])


def _turns(n_words):
    return [{"speaker": "Maya", "text": " ".join(["word"] * n_words)}]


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
        else:
            data = {"title": "Seg", "turns": _turns(600)}
        return LLMResult(data=data, usage={}, duration_s=0.1)


@pytest.fixture
def cfg():
    c = load_podcast().script
    c.refusal_fallback_model = "fallback-model"
    return c


def test_all_ok(monkeypatch, cfg):
    fake = FakeCall()
    monkeypatch.setattr(writer, "call", fake)
    script, skipped = writer.write_script(load_profile(), [_paper(1), _paper(2)], cfg, "d", say=lambda *_: None)
    assert skipped == []
    assert [s.title for s in script.segments] == ["Intro", "Seg", "Seg", "Outro"]
    assert [l for l, _ in fake.labels] == ["script:2612.00001", "script:2612.00002", "script:wrap"]


def test_anchor_key_validated(monkeypatch, cfg):
    from ausculta.models import Anchor

    class KeyCall(FakeCall):
        def __call__(self, prompt, *, model, label, **kw):
            res = super().__call__(prompt, model=model, label=label, **kw)
            if label != "script:wrap":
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


def test_roles_alternate_between_papers():
    from ausculta.config import load_podcast
    cfg = load_podcast().script
    a, b = cfg.hosts[0].name, cfg.hosts[1].name
    assert writer.roles(cfg, 1) == (a, b) and writer.roles(cfg, 2) == (b, a)
    assert f"{b} is the EXPERT" in writer._roles_line(cfg, 2)
