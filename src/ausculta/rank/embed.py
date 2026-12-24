"""Stage 2 — local embedding filter (free, runs on CPU).

Every paper is a point (SPECTER embedding of title + abstract), and so is every paper of your
library (Zotero, key papers, papers you rated "underrated"). A candidate's score is its mean
cosine similarity to its few closest library papers, plus small boosts for keywords and followed
authors: it only has to resemble one part of your work, not the average of all of it.

Each topic of your profile also has its own ranking (its description and the library papers
closest to it), whose best papers always get in. SPECTER separates topics poorly: this is a
safety net, the real scoring by topic is done by the reranker.

Embeddings are cached per (model, paper id) in the SQLite store, so a paper
is only ever embedded once.
"""

from __future__ import annotations

import numpy as np

from ..config import FilterCfg, Profile
from ..models import Paper, ScoredPaper
from ..store import Store

_model_cache: dict = {}


def _model(name: str, max_seq_length: int):
    if name not in _model_cache:
        from sentence_transformers import SentenceTransformer  # slow import
        m = SentenceTransformer(name, device="cpu")
        m.max_seq_length = max_seq_length
        _model_cache[name] = m
    return _model_cache[name]


def paper_text(p: Paper) -> str:
    # SPECTER's training format: title [SEP] abstract
    return f"{p.title} [SEP] {p.abstract}"


def embed_texts(texts: list[str], cfg: FilterCfg) -> np.ndarray:
    m = _model(cfg.embedding_model, cfg.max_seq_length)
    return m.encode(texts, batch_size=32, normalize_embeddings=True,
                    show_progress_bar=len(texts) > 64)


def embed_papers(papers: list[Paper], cfg: FilterCfg, store: Store | None = None) -> np.ndarray:
    """Embeddings for papers, using and filling the cache."""
    key = f"{cfg.embedding_model}@{cfg.max_seq_length}"
    cached = store.get_embeddings(key, [p.id for p in papers]) if store else {}
    todo = [p for p in papers if p.id not in cached]
    if todo:
        new = embed_texts([paper_text(p) for p in todo], cfg)
        fresh = {p.id: v for p, v in zip(todo, new)}
        if store:
            store.put_embeddings(key, fresh)
        cached.update(fresh)
    return np.stack([cached[p.id] for p in papers])


TOPIC_LIBRARY = 10   # library papers that stand for a topic, besides its description


def mean_top(sims: np.ndarray, k: int) -> np.ndarray:
    """Mean of the k largest values of each row."""
    k = min(k, sims.shape[1])
    return np.sort(sims, axis=1)[:, -k:].mean(axis=1)


def _matches(text: str, words: list[str]) -> int:
    t = text.lower()
    return sum(1 for w in words if w.lower() in t)


def score(papers: list[Paper], profile: Profile, library: np.ndarray | None,
          cfg: FilterCfg, store: Store | None = None) -> list[ScoredPaper]:
    """The papers kept for the reranker, best first (blocked ones removed).

    `library`: embeddings of your library, one per row; without any, your interests are used.
    """
    papers = [p for p in papers
              if not _matches(f"{p.title} {p.abstract}", profile.block_keywords)]
    if not papers:
        return []
    vecs = embed_papers(papers, cfg, store)
    if library is None or not len(library):
        library = embed_texts([profile.interests], cfg)
    bonus = np.array([
        cfg.keyword_boost * _matches(f"{p.title} {p.abstract}", profile.boost_keywords)
        + cfg.author_boost * any(a.lower() in " ".join(p.authors).lower() for a in profile.follow_authors)
        for p in papers])
    total = mean_top(vecs @ library.T, cfg.neighbours) + bonus

    keep: set[int] = set()
    if profile.topics:
        described = embed_texts([f"{t.name} [SEP] {t.description}" for t in profile.topics], cfg)
        for d in described:
            near = library[np.argsort(-(library @ d))[:TOPIC_LIBRARY]]
            topic = mean_top(vecs @ np.vstack([d[None], near]).T, cfg.neighbours) + bonus
            keep.update(np.argsort(-topic)[: cfg.per_topic].tolist())
    for i in np.argsort(-total):
        if len(keep) >= cfg.keep_top:
            break
        keep.add(int(i))
    kept = [ScoredPaper(**papers[i].model_dump(), score=round(float(total[i]), 4)) for i in keep]
    return sorted(kept, key=lambda x: x.score, reverse=True)
