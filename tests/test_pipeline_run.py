"""Two episodes on the same day, every model and download replaced by a stub."""

import json

from ausculta import history, pipeline
from ausculta import store as store_mod
from ausculta.audio import assemble
from ausculta.config import load_podcast, load_profile
from ausculta.llm import LLMResult
from ausculta.models import Paper, Pick, ScoredPaper, Script, Segment, TopEntry, Turn
from ausculta.rank import embed, rerank
from ausculta.script import writer
from ausculta.sources import arxiv, fulltext
from ausculta.tts import qwen


def test_second_episode_of_the_day_has_other_papers(monkeypatch, tmp_path):
    for mod in (pipeline, history, store_mod):
        monkeypatch.setattr(mod, "DATA_DIR", tmp_path)
    cfg = load_podcast()
    cfg.biorxiv.enabled = cfg.zotero.enabled = False
    papers = [Paper(id=f"2612.{i:05d}", title=f"P{i}", abstract="A", url="u") for i in range(40)]
    monkeypatch.setattr(arxiv, "fetch", lambda *a: (papers, "rss"))
    monkeypatch.setattr(pipeline, "key_papers", lambda *a: [])
    monkeypatch.setattr(embed, "score", lambda pool, *a: [ScoredPaper(**p.model_dump(), score=1) for p in pool][:30])

    def fake_rerank(profile, filtered, c, rated):
        picks = [Pick(id=p.id, title=p.title, relevance=9, why="w") for p in filtered[:3]]
        top = [TopEntry(id=p.id, title=p.title, score=9, picked=i < 3, summary="s", reason="r")
               for i, p in enumerate(filtered[:10])]
        return picks, {}, top, LLMResult(data={}, usage={}, duration_s=0)

    monkeypatch.setattr(rerank, "rerank", fake_rerank)
    methods = {"2612.00001": "pdf, shortened", "2612.00002": "abstract-only"}
    monkeypatch.setattr(fulltext, "get_fulltext", lambda p, n, say=None: ("text", methods.get(p.id, "html")))
    knew = []
    monkeypatch.setattr(writer, "write_script", lambda profile, material, *a, known, **k: (knew.append(known), Script(
        episode_title="T", summary="S", segments=[
            Segment(title=p.title, paper_id=p.id, turns=[Turn(speaker="Maya", text="hi")], concepts=[f"notion {p.id}"],
                    abstract_only=p.id == "2612.00000") for p, *_ in material]), [])[1:])
    monkeypatch.setattr(qwen, "synthesize", lambda *a, **k: None)
    monkeypatch.setattr(qwen, "clip_paths", lambda *a: [])

    def fake_assemble(script, clips, tts, audio, out):
        out.write_bytes(b"mp3")
        return 1000.0

    monkeypatch.setattr(assemble, "assemble", fake_assemble)

    def run(episode):
        ep = pipeline.run(load_profile(), cfg, episode, say=lambda *_: None)
        return json.loads((ep / "episode.json").read_text())["papers"]

    first, second, tomorrow = run("2026-12-15"), run("2026-12-15-2"), run("2026-12-16")
    assert [p["id"] for p in first] == ["2612.00000", "2612.00001", "2612.00002"]
    assert [p["text_read"] for p in first] == ["abstract", "shortened", "abstract"]  # the 1st was refused
    assert [p["id"] for p in second] == ["2612.00010", "2612.00011", "2612.00012"]   # after the whole top 10
    assert [p["id"] for p in tomorrow] == ["2612.00003", "2612.00004", "2612.00005"]  # runners-up are back
    assert [e["episode"] for e in history.load()] == ["2026-12-16", "2026-12-15-2", "2026-12-15"]
    assert knew[0] == [] and len(knew[1]) == 3 and len(knew[2]) == 6      # notions are remembered
