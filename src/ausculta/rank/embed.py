"""Stage 1 — local embedding filter (free, runs on CPU).

Profile vector = mean of the embeddings of your key papers (title + abstract)
and of your `interests` text. Each candidate is scored by cosine similarity
to that vector, plus small boosts for keywords and followed authors.
Keeps the top `keep_top` candidates for the LLM reranker.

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


def profile_vector(profile: Profile, key_papers: list[Paper], cfg: FilterCfg,
                   store: Store | None = None) -> np.ndarray:
    vecs = [embed_texts([profile.interests], cfg)]
    if key_papers:
        vecs.append(embed_papers(key_papers, cfg, store))
    v = np.concatenate(vecs).mean(axis=0)
    return v / np.linalg.norm(v)


def _matches(text: str, words: list[str]) -> int:
    t = text.lower()
    return sum(1 for w in words if w.lower() in t)


def score(papers: list[Paper], profile: Profile, key_papers: list[Paper],
          cfg: FilterCfg, store: Store | None = None) -> list[ScoredPaper]:
    """Score and sort all candidates (blocked ones removed)."""
    papers = [p for p in papers
              if not _matches(f"{p.title} {p.abstract}", profile.block_keywords)]
    if not papers:
        return []
    pv = profile_vector(profile, key_papers, cfg, store)
    sims = embed_papers(papers, cfg, store) @ pv
    scored = []
    for p, s in zip(papers, sims):
        bonus = cfg.keyword_boost * _matches(f"{p.title} {p.abstract}", profile.boost_keywords)
        if any(a.lower() in " ".join(p.authors).lower() for a in profile.follow_authors):
            bonus += cfg.author_boost
        scored.append(ScoredPaper(**p.model_dump(), score=round(float(s) + bonus, 4)))
    return sorted(scored, key=lambda x: x.score, reverse=True)
