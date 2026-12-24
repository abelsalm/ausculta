"""Orchestrates the stages and keeps every intermediate result on disk.

data/episodes/<episode>/   (the day, then <day>-2, <day>-3…; see episodes.py)
    candidates.json   all fetched papers
    filtered.json     top candidates after the embedding filter (with scores)
    ranked.json       LLM picks (+ why) and the LLM score of every candidate
    top10.md          the 10 best candidates: 2-sentence summary + why chosen / not chosen
    anchors.json      closest paper of your Zotero library to each pick
    fulltext/<id>.txt full text of each pick
    script.json       the script (structured) — script.md is a readable copy
    papers.json       the papers of the script, as shown in the app
    clips/*.wav       one clip per spoken turn
    episode.mp3       the episode, with chapters
    chapters.json     chapter start times
    episode.json      metadata (title, summary, papers, links, duration)

A stage is skipped when its output already exists, so you can delete one file
(e.g. script.json) and rerun to redo only that stage and the ones after it.

The last two stages can run on other machines than the first ones: `voice` needs script.json,
`finish` needs script.json, papers.json, ranked.json and the clips.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import date
from pathlib import Path

from . import history, ratings
from .config import DATA_DIR, PodcastCfg, Profile
from .episodes import parse
from .models import Anchor, Paper, Pick, Script, ScoredPaper, TopEntry
from .store import Store

log = logging.getLogger(__name__)

STAGES = ["fetch", "filter", "rerank", "fulltext", "anchor", "script", "tts", "assemble"]
STAGE_OUTPUTS = {
    "fetch": ["candidates.json"],
    "filter": ["filtered.json"],
    "rerank": ["ranked.json", "top10.md"],
    "fulltext": ["fulltext"],
    "anchor": ["anchors.json"],
    "script": ["script.json", "script.md", "papers.json"],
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


def key_paper_ids(profile: Profile) -> list[str]:
    """Key papers as ids: arXiv ids as given, DOIs normalised ('10.x/y', lower-case)."""
    from .sources import doi
    return [doi.normalize(k) if doi.is_doi(k) else k for k in profile.key_papers]


def key_papers(profile: Profile, zotero_cfg=None, say=print) -> list[Paper]:
    """Metadata of the profile's key papers (arXiv ids or DOIs), cached in data/key_papers.json."""
    from .sources import arxiv, doi

    ids = key_paper_ids(profile)
    cache = DATA_DIR / "key_papers.json"
    cached = {p["id"]: Paper(**p) for p in _read_json(cache)} if cache.exists() else {}
    missing = [i for i in ids if i not in cached]
    if missing:
        dois = [i for i in missing if doi.is_doi(i)]
        arxiv_ids = [i for i in missing if not doi.is_doi(i)]
        for p in arxiv.fetch_by_ids(arxiv_ids) if arxiv_ids else []:
            cached[p.id] = p
        if dois:
            items = []
            if zotero_cfg is not None and zotero_cfg.enabled:
                from . import zotero
                items = zotero.load_library(zotero_cfg, say=say)
            for p in doi.fetch_by_dois(dois, items):
                cached[p.id] = p
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        _write_json(cache, [p.model_dump() for p in cached.values()])
    found = [cached[i] for i in ids if i in cached]
    if len(found) < len(ids):
        say(f"[filter] {len(ids) - len(found)} key paper(s) not found: "
            f"{', '.join(i for i in ids if i not in cached)}")
    return found


def library_vectors(profile: Profile, cfg: PodcastCfg, store: Store, rated: list[dict], say=print):
    """Embeddings of what you already like: Zotero library, key papers, papers you found underrated."""
    import numpy as np

    from . import zotero
    from .rank import embed
    parts = []
    if cfg.zotero.enabled and (items := zotero.load_library(cfg.zotero, say=say)):
        parts.append(zotero.library_vectors(items, cfg.filter, store))
    liked = [p for r in rated if r["rating"] == "under" and (p := store.get_paper(r["id"]))]
    if known := key_papers(profile, cfg.zotero, say) + liked:
        parts.append(embed.embed_papers(known, cfg.filter, store))
    return np.vstack(parts) if parts else None


def top10_markdown(episode: str, top: list[TopEntry], papers: dict[str, ScoredPaper]) -> str:
    """Readable digest of the day's 10 best candidates (picked ones first)."""
    lines = [f"# Top 10 — {episode}", "",
             "The papers picked for the episode, then the closest runners-up. "
             "Score = reranker relevance (0–10).", ""]
    for i, t in enumerate(top, 1):
        p = papers.get(t.id)
        mark = "🎧 **picked**" if t.picked else "not picked"
        src = f"{p.label}" if p else t.id
        link = f" — [link]({p.url})" if p and p.url else ""
        topic = f" · {t.topic}" if t.topic else ""
        lines += [f"## {i}. {t.title}", "",
                  f"{mark} · score {t.score:.0f}/10{topic} · {src}{link}", "",
                  t.summary, "",
                  f"*{'Why chosen' if t.picked else 'Why not chosen'}:* {t.reason or '—'}", ""]
    return "\n".join(lines)


def script_to_markdown(script: Script) -> str:
    out = [f"# {script.episode_title}", "", script.summary, ""]
    for seg in script.segments:
        out += [f"## {seg.title}" + (f"  ({seg.paper_id})" if seg.paper_id else ""), ""]
        out += [f"**{t.speaker}:** {t.text}" for t in seg.turns]
        out.append("")
    out.append(f"_{script.word_count()} words_")
    return "\n".join(out)


class NoEpisode(Exception):
    """Nothing worth an episode today (no papers, or none picked). Not an error."""


def run(profile: Profile, cfg: PodcastCfg, episode: str | None = None,
        until: str = "assemble", say=print, quiet: bool = False) -> Path:
    """Run the stages up to `until`.

    quiet: hide per-paper details (titles, ids, Zotero matches) from the messages, for
    public logs (GitHub Actions on a public repo); counts and timings are still shown.
    """
    detail = (lambda *_a, **_k: None) if quiet else say
    episode = episode or date.today().isoformat()
    parse(episode)  # must be a day, or a day and a number
    ep = DATA_DIR / "episodes" / episode
    ep.mkdir(parents=True, exist_ok=True)
    store = Store()
    stop_after = STAGES.index(until)

    def stage(name: str) -> bool:
        return STAGES.index(name) <= stop_after

    # 1. Fetch ─────────────────────────────────────────────────────────────
    if not (ep / "candidates.json").exists():
        from .sources import arxiv, biorxiv
        papers, hows = [], []
        if profile.categories:
            say(f"[fetch] arXiv {', '.join(profile.categories)} (mode={cfg.fetch.mode})")
            try:
                ax, how = arxiv.fetch(profile.categories, cfg.fetch.mode,
                                      cfg.fetch.lookback_days, cfg.fetch.max_per_category)
                papers += ax
                hows.append(f"arxiv {how}")
                say(f"[fetch] arXiv: {len(ax)} papers via {how}")
            except Exception as e:  # noqa: BLE001 — one source down must not kill the episode
                say(f"[fetch] WARNING: arXiv unavailable ({type(e).__name__}: {str(e)[:120]}); "
                    "continuing without it")
        if cfg.biorxiv.enabled and profile.biorxiv_categories:
            say(f"[fetch] bioRxiv {', '.join(profile.biorxiv_categories)} "
                f"(last {cfg.biorxiv.lookback_days} days)")
            try:
                bx = biorxiv.fetch_window(profile.biorxiv_categories, cfg.biorxiv.lookback_days)
                papers += bx
                hows.append(f"biorxiv {cfg.biorxiv.lookback_days}d")
                say(f"[fetch] bioRxiv: {len(bx)} new preprints")
            except Exception as e:  # noqa: BLE001
                say(f"[fetch] WARNING: bioRxiv unavailable ({type(e).__name__}: {str(e)[:120]}); "
                    "continuing without it")
        store.add_papers(papers)
        _write_json(ep / "candidates.json",
                    {"how": ", ".join(hows), "papers": [p.model_dump() for p in papers]})
    cand = _read_json(ep / "candidates.json")
    papers = [Paper(**p) for p in cand["papers"]]
    if not papers:
        raise NoEpisode("No papers fetched.")
    if not stage("filter"):
        return ep

    rated = ratings.load(DATA_DIR / "ratings.json")

    # 2. Embedding filter ─────────────────────────────────────────────────
    if not (ep / "filtered.json").exists():
        from .rank import embed
        library = library_vectors(profile, cfg, store, rated, say)
        say(f"[filter] comparing {len(papers)} papers with {0 if library is None else len(library)} "
            f"papers you know and {len(profile.topics)} topics")
        shown = history.shown_ids(history.load(), cfg.id, episode)
        featured = store.featured_ids(except_episode=episode) | shown
        kp_ids = set(key_paper_ids(profile))
        pool = [p for p in papers if p.id not in featured and p.id.lower() not in kp_ids]
        if skipped := sum(p.id in shown for p in papers):
            say(f"[filter] left out {skipped} paper(s) already shown in earlier episodes")
        scored = embed.score(pool, profile, library, cfg.filter, store)
        _write_json(ep / "filtered.json", [p.model_dump() for p in scored])
        say(f"[filter] kept top {len(scored)} (best score {scored[0].score:.3f})" if scored
            else "[filter] nothing left after filtering")
    filtered = [ScoredPaper(**p) for p in _read_json(ep / "filtered.json")]
    if not filtered:
        raise NoEpisode("No candidates after filtering.")
    if not stage("rerank"):
        return ep

    # 3. LLM rerank ───────────────────────────────────────────────────────
    if not (ep / "ranked.json").exists():
        from .rank import rerank
        say(f"[rerank] {len(filtered)} abstracts → {cfg.rerank.model} (effort {cfg.rerank.effort})")
        picks, scores, top, res = rerank.rerank(profile, filtered, cfg.rerank, rated)
        _write_json(ep / "ranked.json", {"picks": [p.model_dump() for p in picks], "scores": scores,
                                         "top": [t.model_dump() for t in top]})
        (ep / "top10.md").write_text(top10_markdown(ep.name, top, {p.id: p for p in filtered}))
        say(f"[rerank] {len(picks)} picks in {res.duration_s}s")
        for p in picks:
            detail(f"    • {p.relevance:.0f}/10  {p.title}")
    picks = [Pick(**p) for p in _read_json(ep / "ranked.json")["picks"]]
    if not picks:
        raise NoEpisode("The reranker picked no paper today.")
    by_id = {p.id: p for p in papers}
    if not stage("fulltext"):
        return ep

    # 4. Full text ────────────────────────────────────────────────────────
    ft_dir = ep / "fulltext"
    if not ft_dir.exists():
        from .sources import fulltext
        tmp = ep / "fulltext.partial"
        tmp.mkdir(exist_ok=True)
        for pk in picks:
            p = by_id[pk.id]
            text, method = fulltext.get_fulltext(p, cfg.script.max_words_per_paper_input, say=say)
            (tmp / f"{p.safe_id}.txt").write_text(text)
            (tmp / f"{p.safe_id}.method").write_text(method)
            detail(f"[fulltext] {p.label}: {method}, {len(text.split())} words")
        tmp.rename(ft_dir)
        read = [fulltext.coverage(f.read_text()) for f in sorted(ft_dir.glob("*.method"))]
        say("[fulltext] " + ", ".join(f"{read.count(c)} {c}" for c in ("full", "shortened", "abstract")
                                      if c in read))
        if "abstract" in read:
            say("[fulltext] WARNING: some full texts could not be downloaded; using the abstract")
    if not stage("anchor"):
        return ep

    # 5. Zotero anchors ───────────────────────────────────────────────────
    if not (ep / "anchors.json").exists():
        cands: dict[str, list[Anchor]] = {}
        if cfg.zotero.enabled:
            from . import zotero
            items = zotero.load_library(cfg.zotero, say=say)
            cands = zotero.match([by_id[pk.id] for pk in picks], items, cfg.filter,
                                 cfg.zotero, store)
            for pid, lst in cands.items():
                detail(f"[anchor] {by_id[pid].label}: "
                    + "; ".join(("(already in library) " if a.same_paper else "")
                                + f"{a.first_author or '?'} {a.year or ''} {a.title[:45]} ({a.similarity:.2f})"
                                for a in lst))
            if len(cands) < len(picks):
                say(f"[anchor] {len(picks) - len(cands)} pick(s) with no library paper above "
                    f"{cfg.zotero.min_similarity}")
        _write_json(ep / "anchors.json", {k: [a.model_dump() for a in v] for k, v in cands.items()})
    anchors_by_id = {k: [Anchor(**a) for a in v] for k, v in _read_json(ep / "anchors.json").items()}
    material = [(by_id[pk.id], pk, (ft_dir / f"{by_id[pk.id].safe_id}.txt").read_text(),
                 (ft_dir / f"{by_id[pk.id].safe_id}.method").read_text(), anchors_by_id.get(pk.id, []))
                for pk in picks]
    if not stage("script"):
        return ep

    # 6. Script ───────────────────────────────────────────────────────────
    if not (ep / "script.json").exists():
        from .script import writer
        say(f"[script] {cfg.script.model} (effort {cfg.script.effort}), "
            f"target {cfg.script.target_words} words — this takes a few minutes")
        script, skipped = writer.write_script(
            profile, material, cfg.script, episode, say=say,
            known=history.known_concepts(history.load(), cfg.id, episode))
        for seg in script.segments:
            if seg.anchor_key:
                a = next(a for a in anchors_by_id[seg.paper_id] if a.zotero_key == seg.anchor_key)
                detail(f"[script] {seg.paper_id} anchored to: {a.first_author or '?'} {a.year or ''} {a.title[:60]}")
        _write_json(ep / "script.json", script.model_dump())
        (ep / "script.md").write_text(script_to_markdown(script))
        say(f"[script] {script.word_count()} words, {len(script.segments)} segments"
            + (f", skipped {len(skipped)} paper(s)" if skipped else ""))
        est = script.word_count() / cfg.script.words_per_minute
        if not cfg.script.min_minutes <= est <= cfg.script.max_minutes:
            say(f"[script] WARNING: about {est:.1f} min expected, outside "
                f"{cfg.script.min_minutes:g}–{cfg.script.max_minutes:g} min")
        from .sources.fulltext import coverage
        read = {p.id: coverage(method) for p, _, _, method, _ in material}
        read |= {s.paper_id: "abstract" for s in script.segments if s.paper_id and s.abstract_only}
        used_anchor: dict[str, dict] = {}
        for seg in script.segments:
            for a in anchors_by_id.get(seg.paper_id or "", []):
                if a.zotero_key == seg.anchor_key or (a.same_paper and seg.paper_id not in used_anchor):
                    used_anchor[seg.paper_id] = a.model_dump(exclude={"abstract", "paper_id"})
        covered = {s.paper_id for s in script.segments if s.paper_id}
        _write_json(ep / "papers.json", [
            {"id": pk.id, "source": p.source, "title": pk.title, "why": pk.why, "url": p.url,
             "pdf_url": p.pdf_url, "authors": p.authors,
             "text_read": read[pk.id],   # full | shortened | abstract
             "zotero_anchor": used_anchor.get(pk.id)}
            for p, pk, *_ in material if pk.id in covered])
    if stage("tts"):
        voice(cfg, episode, say=say)
    if stage("assemble"):
        finish(cfg, episode, say=say)
    return ep


def voice(cfg: PodcastCfg, episode: str, part: int = 1, parts: int = 1, say=print) -> None:
    """7. Voice the script, or one of `parts` shares of it (on several machines at once)."""
    from .tts import qwen

    ep = DATA_DIR / "episodes" / episode
    script = Script(**_read_json(ep / "script.json"))
    todo = qwen.split(qwen.lines(script), parts)[part - 1]
    say(f"[tts] Qwen3-TTS ({cfg.tts.method}), part {part}/{parts}: {len(todo)} turns")
    qwen.synthesize(todo, cfg.tts, cfg.script.hosts, ep / "clips", say=say)


def finish(cfg: PodcastCfg, episode: str, say=print) -> None:
    """8. Join the clips into episode.mp3 and record the episode."""
    ep = DATA_DIR / "episodes" / episode
    if (ep / "episode.mp3").exists():
        return
    from .audio import assemble
    from .tts import qwen

    script = Script(**_read_json(ep / "script.json"))
    papers = _read_json(ep / "papers.json")
    duration = assemble.assemble(script, qwen.clip_paths(script, ep / "clips"), cfg.tts, cfg.audio,
                                 ep / "episode.mp3")
    if not cfg.script.min_minutes <= duration / 60 <= cfg.script.max_minutes:
        say(f"[assemble] WARNING: {duration / 60:.1f} min, outside "
            f"{cfg.script.min_minutes:g}–{cfg.script.max_minutes:g} min")
    _write_json(ep / "episode.json", {
        "episode": episode, "podcast": cfg.name, "title": script.episode_title,
        "summary": script.summary, "duration_s": round(duration, 1), "papers": papers})
    store = Store()
    store.mark_featured([p["id"] for p in papers], episode)
    history.save(history.add(history.load(), history.entry(
        cfg.id, episode, script.episode_title, papers, _read_json(ep / "ranked.json")["top"],
        [c for s in script.segments for c in s.concepts])))
    store.record_episode(episode, script.episode_title, str(ep / "episode.mp3"), duration)
    say(f"[assemble] episode.mp3 ({duration / 60:.1f} min, "
        f"{script.word_count() / (duration / 60):.0f} words per minute)")
