"""Stage 2 — LLM rerank of the top candidates' abstracts (cheap model, one call)."""

from __future__ import annotations

import re

from ..config import Profile, RerankCfg
from ..llm import LLMResult, call, load_prompt
from ..models import Pick, ScoredPaper, TopEntry

TOP_N = 10

SCHEMA = {
    "type": "object",
    "properties": {
        "scores": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"n": {"type": "integer"}, "score": {"type": "number"}},
                "required": ["n", "score"],
                "additionalProperties": False,
            },
        },
        "picks": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"n": {"type": "integer"}, "why": {"type": "string"}},
                "required": ["n", "why"],
                "additionalProperties": False,
            },
        },
        "top": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"n": {"type": "integer"}, "summary": {"type": "string"},
                               "reason": {"type": "string"}},
                "required": ["n", "summary", "reason"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["scores", "picks", "top"],
    "additionalProperties": False,
}


def build_prompt(profile: Profile, candidates: list[ScoredPaper], n_pick: int) -> str:
    lines = [
        "# Researcher profile",
        profile.interests.strip(),
        "",
        f"# Task\nScore all {len(candidates)} candidates, pick up to {n_pick} for today's episode, "
        f"then fill `top` for the {min(TOP_N, len(candidates))} highest-scored candidates.",
        "",
        "# Candidates",
    ]
    for i, p in enumerate(candidates, 1):
        lines += [f"\n[{i}] {p.title}", f"Categories: {', '.join(p.categories)}",
                  f"Abstract: {p.abstract}"]
    return "\n".join(lines)


def _first_sentences(text: str, n: int = 2) -> str:
    return " ".join(re.split(r"(?<=[.!?])\s+", text.strip())[:n])


def build_top(candidates: list[ScoredPaper], picks: list[Pick], scores: dict[str, float],
              entries: list[dict]) -> list[TopEntry]:
    """The 10 best-scored candidates (picks first), with the model's summaries and reasons.

    Missing entries fall back to the first two sentences of the abstract.
    """
    by_n = {i: p for i, p in enumerate(candidates, 1)}
    text = {by_n[e["n"]].id: e for e in entries if e.get("n") in by_n}
    picked = [pk.id for pk in picks]
    rest = sorted((p for p in candidates if p.id not in picked),
                  key=lambda p: (scores.get(p.id, 0.0), p.score), reverse=True)
    by_id = {p.id: p for p in candidates}
    chosen = [by_id[i] for i in picked if i in by_id] + rest
    top = []
    for p in chosen[:TOP_N]:
        e = text.get(p.id, {})
        top.append(TopEntry(id=p.id, title=p.title, score=scores.get(p.id, 0.0),
                            picked=p.id in picked,
                            summary=e.get("summary") or _first_sentences(p.abstract),
                            reason=e.get("reason", "")))
    return top


def rerank(profile: Profile, candidates: list[ScoredPaper], cfg: RerankCfg
           ) -> tuple[list[Pick], dict[str, float], list[TopEntry], LLMResult]:
    """Return (picks, all_scores_by_id, top10, raw_result)."""
    result = call(
        build_prompt(profile, candidates, cfg.pick),
        model=cfg.model, effort=cfg.effort, schema=SCHEMA,
        system_prompt=load_prompt("rerank"), label="rerank",
    )
    by_n = {i: p for i, p in enumerate(candidates, 1)}
    scores = {by_n[s["n"]].id: float(s["score"]) for s in result.data["scores"] if s["n"] in by_n}
    picks, seen = [], set()
    for pk in result.data["picks"]:
        p = by_n.get(pk["n"])
        if p is None or p.id in seen:
            continue
        seen.add(p.id)
        picks.append(Pick(id=p.id, title=p.title, relevance=scores.get(p.id, 0.0), why=pk["why"]))
    picks = picks[: cfg.pick]
    return picks, scores, build_top(candidates, picks, scores, result.data.get("top", [])), result
