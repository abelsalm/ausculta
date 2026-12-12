"""Data objects shared by every pipeline stage.

Each stage reads and writes these as JSON in data/episodes/<date>/, so any
stage can be rerun on its own and its output inspected by hand.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Paper(BaseModel):
    """One item from a source (today: arXiv), normalised."""

    id: str                      # arXiv id without version, e.g. "2612.17340"
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str
    categories: list[str] = Field(default_factory=list)
    url: str                     # abstract page
    pdf_url: str | None = None
    published: str | None = None  # ISO date
    source: str = "arxiv"
    announce_type: str | None = None  # new | cross | replace (RSS only)


class ScoredPaper(Paper):
    score: float                 # embedding similarity + boosts


class Pick(BaseModel):
    """A paper chosen by the reranker, with the reason it matters to you."""

    id: str
    title: str
    relevance: float             # 0–10, from the reranker
    why: str                     # one or two sentences, addressed to the listener


class Turn(BaseModel):
    speaker: str                 # host name
    text: str


class Segment(BaseModel):
    """One chapter of the episode (intro, one paper, outro)."""

    title: str
    paper_id: str | None = None
    turns: list[Turn]


class Script(BaseModel):
    episode_title: str
    summary: str                 # 2–3 sentence show notes
    segments: list[Segment]

    def word_count(self) -> int:
        return sum(len(t.text.split()) for s in self.segments for t in s.turns)
