"""Stage 2 — LLM rerank of the top candidates' abstracts (cheap model, one call)."""

from __future__ import annotations

from ..config import Profile, RerankCfg
from ..llm import LLMResult, call, load_prompt
from ..models import Pick, ScoredPaper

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
    },
    "required": ["scores", "picks"],
    "additionalProperties": False,
}


def build_prompt(profile: Profile, candidates: list[ScoredPaper], n_pick: int) -> str:
    lines = [
        "# Researcher profile",
        profile.interests.strip(),
        "",
        f"# Task\nScore all {len(candidates)} candidates, then pick up to {n_pick} for today's episode.",
        "",
        "# Candidates",
    ]
    for i, p in enumerate(candidates, 1):
        lines += [f"\n[{i}] {p.title}", f"Categories: {', '.join(p.categories)}",
                  f"Abstract: {p.abstract}"]
    return "\n".join(lines)


def rerank(profile: Profile, candidates: list[ScoredPaper], cfg: RerankCfg
           ) -> tuple[list[Pick], dict[str, float], LLMResult]:
    """Return (picks, all_scores_by_id, raw_result)."""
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
    return picks[: cfg.pick], scores, result
