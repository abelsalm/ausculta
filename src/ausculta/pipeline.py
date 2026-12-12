"""Orchestrates the stages and keeps every intermediate result on disk.

data/episodes/<episode>/
    candidates.json   all fetched papers
    filtered.json     top candidates after the embedding filter (with scores)
    ranked.json       LLM picks (+ why) and the LLM score of every candidate
    fulltext/<id>.txt full text of each pick
    script.json       the script (structured) — script.md is a readable copy
    clips/*.wav       one clip per spoken turn
    episode.mp3       the episode, with chapters
    chapters.json     chapter start times
    episode.json      metadata (title, summary, papers, links, duration)

A stage is skipped when its output already exists, so you can delete one file
(e.g. script.json) and rerun to redo only that stage and the ones after it.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import date
from pathlib import Path

from .config import DATA_DIR, PodcastCfg, Profile
from .models import Paper, Pick, Script, ScoredPaper
from .store import Store

log = logging.getLogger(__name__)

STAGES = ["fetch", "filter", "rerank", "fulltext", "script", "tts", "assemble"]
STAGE_OUTPUTS = {
    "fetch": ["candidates.json"],
    "filter": ["filtered.json"],
    "rerank": ["ranked.json"],
    "fulltext": ["fulltext"],
    "script": ["script.json", "script.md"],
    "tts": ["clips"],
    "assemble": ["episode.mp3", "chapters.json", "episode.json"],
}


def _write_json(path: Path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False))


def _read_json(path: Path):
    return json.loads(path.read_text())


def clear_from(ep_dir: Path, stage: str) -> None:
    """Delete the outputs of `stage` and every later stage."""
    for s in STAGES[STAGES.index(stage):]:
        for name in STAGE_OUTPUTS[s]:
            p = ep_dir / name
            if p.is_dir():
                shutil.rmtree(p)
            elif p.exists():
                p.unlink()


def key_papers(profile: Profile) -> list[Paper]:
    """Metadata of the profile's key papers, cached in data/key_papers.json."""
    from .sources import arxiv

    cache = DATA_DIR / "key_papers.json"
    cached = {p["id"]: Paper(**p) for p in _read_json(cache)} if cache.exists() else {}
    missing = [i for i in profile.key_papers if i not in cached]
    if missing:
        for p in arxiv.fetch_by_ids(missing):
            cached[p.id] = p
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _write_json(cache, [p.model_dump() for p in cached.values()])
    return [cached[i] for i in profile.key_papers if i in cached]


def script_to_markdown(script: Script) -> str:
    out = [f"# {script.episode_title}", "", script.summary, ""]
    for seg in script.segments:
        out += [f"## {seg.title}" + (f"  (arXiv:{seg.paper_id})" if seg.paper_id else ""), ""]
        out += [f"**{t.speaker}:** {t.text}" for t in seg.turns]
        out.append("")
    out.append(f"_{script.word_count()} words_")
    return "\n".join(out)


def run(profile: Profile, cfg: PodcastCfg, episode: str | None = None,
        until: str = "assemble", say=print) -> Path:
    episode = episode or date.today().isoformat()
    ep = DATA_DIR / "episodes" / episode
    ep.mkdir(parents=True, exist_ok=True)
    store = Store()
    stop_after = STAGES.index(until)

    def stage(name: str) -> bool:
        return STAGES.index(name) <= stop_after

    # 1. Fetch ─────────────────────────────────────────────────────────────
    if not (ep / "candidates.json").exists():
        from .sources import arxiv
        say(f"[fetch] arXiv {', '.join(profile.categories)} (mode={cfg.fetch.mode})")
        papers, how = arxiv.fetch(profile.categories, cfg.fetch.mode,
                                  cfg.fetch.lookback_days, cfg.fetch.max_per_category)
        store.add_papers(papers)
        _write_json(ep / "candidates.json",
                    {"how": how, "papers": [p.model_dump() for p in papers]})
        say(f"[fetch] {len(papers)} papers via {how}")
    cand = _read_json(ep / "candidates.json")
    papers = [Paper(**p) for p in cand["papers"]]
    if not papers:
        raise RuntimeError("No papers fetched.")
    if not stage("filter"):
        return ep

    # 2. Embedding filter ─────────────────────────────────────────────────
    if not (ep / "filtered.json").exists():
        from .rank import embed
        kp = key_papers(profile)
        say(f"[filter] profile from {len(kp)} key papers + interests; "
            f"scoring {len(papers)} papers with {cfg.filter.embedding_model}")
        featured = store.featured_ids()
        pool = [p for p in papers if p.id not in featured and p.id not in profile.key_papers]
        scored = embed.score(pool, profile, kp, cfg.filter, store)[: cfg.filter.keep_top]
        _write_json(ep / "filtered.json", [p.model_dump() for p in scored])
        say(f"[filter] kept top {len(scored)} (best score {scored[0].score:.3f})" if scored
            else "[filter] nothing left after filtering")
    filtered = [ScoredPaper(**p) for p in _read_json(ep / "filtered.json")]
    if not filtered:
        raise RuntimeError("No candidates after filtering.")
    if not stage("rerank"):
        return ep

    # 3. LLM rerank ───────────────────────────────────────────────────────
    if not (ep / "ranked.json").exists():
        from .rank import rerank
        say(f"[rerank] {len(filtered)} abstracts → {cfg.rerank.model} (effort {cfg.rerank.effort})")
        picks, scores, res = rerank.rerank(profile, filtered, cfg.rerank)
        _write_json(ep / "ranked.json", {"picks": [p.model_dump() for p in picks], "scores": scores})
        say(f"[rerank] {len(picks)} picks in {res.duration_s}s")
        for p in picks:
            say(f"    • {p.relevance:.0f}/10  {p.title}")
    picks = [Pick(**p) for p in _read_json(ep / "ranked.json")["picks"]]
    if not picks:
        raise RuntimeError("The reranker picked no paper today.")
    if not stage("fulltext"):
        return ep

    # 4. Full text ────────────────────────────────────────────────────────
    ft_dir = ep / "fulltext"
    if not ft_dir.exists():
        from .sources import fulltext
        tmp = ep / "fulltext.partial"
        tmp.mkdir(exist_ok=True)
        for p in picks:
            text, method = fulltext.get_fulltext(p.id, cfg.script.max_words_per_paper_input)
            (tmp / f"{p.id}.txt").write_text(text)
            (tmp / f"{p.id}.method").write_text(method)
            say(f"[fulltext] {p.id}: {method}, {len(text.split())} words")
        tmp.rename(ft_dir)
    by_id = {p.id: p for p in papers}
    material = [(by_id[pk.id], pk, (ft_dir / f"{pk.id}.txt").read_text(),
                 (ft_dir / f"{pk.id}.method").read_text()) for pk in picks]
    if not stage("script"):
        return ep

    # 5. Script ───────────────────────────────────────────────────────────
    if not (ep / "script.json").exists():
        from .script import writer
        say(f"[script] {cfg.script.model} (effort {cfg.script.effort}), one call per paper, "
            f"target {cfg.script.target_words} words — this takes a few minutes")
        script, skipped = writer.write_script(profile, material, cfg.script, episode, say=say)
        _write_json(ep / "script.json", script.model_dump())
        (ep / "script.md").write_text(script_to_markdown(script))
        say(f"[script] {script.word_count()} words, {len(script.segments)} segments"
            + (f", skipped {[p.id for p in skipped]}" if skipped else ""))
    script = Script(**_read_json(ep / "script.json"))
    covered = {s.paper_id for s in script.segments if s.paper_id}
    picks = [pk for pk in picks if pk.id in covered]
    if not stage("tts"):
        return ep

    # 6. TTS (resumable: existing clips are kept) ─────────────────────────
    from .tts import kokoro_tts
    say(f"[tts] Kokoro, speed {cfg.tts.speed}")
    clips = kokoro_tts.synthesize_script(
        script, cfg.script, cfg.tts, ep / "clips",
        progress=lambda d, t: say(f"[tts] {d}/{t} turns") if d % 10 == 0 or d == t else None)
    if not stage("assemble"):
        return ep

    # 7. Assemble ─────────────────────────────────────────────────────────
    if not (ep / "episode.mp3").exists():
        from .audio import assemble
        duration = assemble.assemble(script, clips, cfg.tts, cfg.audio, ep / "episode.mp3")
        _write_json(ep / "episode.json", {
            "episode": episode,
            "podcast": cfg.name,
            "title": script.episode_title,
            "summary": script.summary,
            "duration_s": round(duration, 1),
            "papers": [{"id": pk.id, "title": pk.title, "why": pk.why,
                        "url": by_id[pk.id].url, "pdf_url": by_id[pk.id].pdf_url,
                        "authors": by_id[pk.id].authors} for pk in picks],
        })
        store.mark_featured([pk.id for pk in picks], episode)
        store.record_episode(episode, script.episode_title, str(ep / "episode.mp3"), duration)
        say(f"[assemble] {ep / 'episode.mp3'} ({duration / 60:.1f} min)")
    return ep
