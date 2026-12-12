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
            "Full text. " * 50, "html")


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
