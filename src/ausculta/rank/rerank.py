"""Stage 3 — LLM rerank of the top candidates' abstracts (cheap model, one call)."""

from __future__ import annotations

import re

from ..config import Profile, RerankCfg
from ..llm import LLMResult, call, load_prompt
from ..models import Pick, ScoredPaper, TopEntry
from ..ratings import prompt_lines

TOP_N = 10
MIN_TOPIC_SCORE = 4   # below this for every topic, a paper gets no topic label



def schema(n_topics: int) -> dict:
    def items(props: dict) -> dict:
        return {"type": "array", "items": {"type": "object", "properties": props,
                                           "required": list(props), "additionalProperties": False}}

    integer, number, text = {"type": "integer"}, {"type": "number"}, {"type": "string"}
    return {
        "type": "object",
        "properties": {
            "scores": items({"n": integer, "topics": {"type": "array", "items": integer,
                                                      "minItems": n_topics, "maxItems": n_topics},
                             "score": number}),
            "picks": items({"n": integer, "why": text}),
            "top": items({"n": integer, "summary": text, "reason": text}),
        },
        "required": ["scores", "picks", "top"],
        "additionalProperties": False,
    }


def build_prompt(profile: Profile, candidates: list[ScoredPaper], n_pick: int,
                 ratings: list[dict] | None = None) -> str:
    lines = ["# Researcher profile", profile.interests.strip()]
    if profile.topics:
        lines += ["", "# Topics, in order"]
        lines += [f"{i}. {t.name}: {t.description}" for i, t in enumerate(profile.topics, 1)]
    lines += prompt_lines(ratings or [])
    lines += [
        "",
        f"# Task\nScore all {len(candidates)} candidates, pick exactly {min(n_pick, len(candidates))} "
        f"for today's episode, then fill `top` for the {min(TOP_N, len(candidates))} highest-scored "
        "candidates.",
        "",
        "# Candidates",
    ]
    for i, p in enumerate(candidates, 1):
        lines += [f"\n[{i}] {p.title}", f"Categories: {', '.join(p.categories)}",
                  f"Abstract: {p.abstract}"]
    return "\n".join(lines)


def best_topic(profile: Profile, values: list[int]) -> str | None:
    """The topic the paper serves best, or None when it serves none of them well."""
    if len(values) != len(profile.topics) or not values or max(values) < MIN_TOPIC_SCORE:
        return None
    return profile.topics[values.index(max(values))].name


def _first_sentences(text: str, n: int = 2) -> str:
    return " ".join(re.split(r"(?<=[.!?])\s+", text.strip())[:n])


def build_top(candidates: list[ScoredPaper], picks: list[Pick], scores: dict[str, float],
              entries: list[dict], topics: dict[str, str | None] | None = None) -> list[TopEntry]:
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
                            reason=e.get("reason", ""), topic=(topics or {}).get(p.id)))
    return top


def rerank(profile: Profile, candidates: list[ScoredPaper], cfg: RerankCfg,
           ratings: list[dict] | None = None
           ) -> tuple[list[Pick], dict[str, float], list[TopEntry], LLMResult]:
    """Return (picks, all_scores_by_id, top10, raw_result)."""
    result = call(
        build_prompt(profile, candidates, cfg.pick, ratings),
        model=cfg.model, effort=cfg.effort, schema=schema(len(profile.topics)),
        system_prompt=load_prompt("rerank"), label="rerank",
    )
    by_n = {i: p for i, p in enumerate(candidates, 1)}
    rows = [s for s in result.data["scores"] if s["n"] in by_n]
    scores = {by_n[s["n"]].id: float(s["score"]) for s in rows}
    topics = {by_n[s["n"]].id: best_topic(profile, s.get("topics") or []) for s in rows}
    entries = {by_n[t["n"]].id: t for t in result.data.get("top", []) if t["n"] in by_n}
    why = {by_n[pk["n"]].id: pk["why"] for pk in result.data["picks"] if pk["n"] in by_n}
    # Always the full number of papers: the best-scored ones complete a short list.
    order = list(why) + sorted((p.id for p in candidates if p.id not in why),
                               key=lambda i: scores.get(i, 0.0), reverse=True)
    by_id = {p.id: p for p in candidates}
    picks = [Pick(id=i, title=by_id[i].title, relevance=scores.get(i, 0.0),
                  why=why.get(i) or entries.get(i, {}).get("summary") or _first_sentences(by_id[i].abstract))
             for i in order[: cfg.pick]]
    picks.sort(key=lambda p: p.relevance, reverse=True)      # the main paper comes first
    return picks, scores, build_top(candidates, picks, scores, result.data.get("top", []), topics), result
