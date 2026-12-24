"""Data objects shared by every pipeline stage.

Each stage reads and writes these as JSON in data/episodes/<episode>/, so any
stage can be rerun on its own and its output inspected by hand.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class Paper(BaseModel):
    """One item from a source (today: arXiv), normalised."""

    id: str                      # arXiv id without version ("2612.17340") or bioRxiv DOI
    title: str
    authors: list[str] = Field(default_factory=list)
    abstract: str
    categories: list[str] = Field(default_factory=list)
    url: str                     # abstract page
    pdf_url: str | None = None
    published: str | None = None  # ISO date
    source: str = "arxiv"        # arxiv | biorxiv | doi (key papers)
    announce_type: str | None = None  # new | cross | replace

    @property
    def safe_id(self) -> str:
        """The id usable as a file name (bioRxiv DOIs contain '/')."""
        return self.id.replace("/", "_")

    @property
    def label(self) -> str:
        return {"arxiv": f"arXiv:{self.id}", "biorxiv": f"bioRxiv doi:{self.id}"}.get(
            self.source, f"doi:{self.id}")


class Anchor(BaseModel):
    """The closest paper of the user's Zotero library to a picked paper."""

    paper_id: str                # the picked paper
    zotero_key: str
    title: str
    first_author: str | None = None
    year: str | None = None
    abstract: str = ""
    similarity: float            # cosine similarity of the embeddings
    same_paper: bool = False     # the picked paper is already in the library


class ScoredPaper(Paper):
    score: float                 # embedding similarity + boosts


class Pick(BaseModel):
    """A paper chosen by the reranker, with the reason it matters to you."""

    id: str
    title: str
    relevance: float             # 0–10, from the reranker
    why: str                     # one or two sentences, addressed to the listener


class TopEntry(BaseModel):
    """One of the day's 10 best-scored candidates, for the top-10 digest."""

    id: str
    title: str
    score: float                 # reranker score, 0–10
    picked: bool
    summary: str                 # two sentences
    reason: str                  # why chosen / why close but not chosen
    topic: str | None = None     # the topic of your profile it serves best


class Turn(BaseModel):
    speaker: str                 # host name
    text: str                    # plain text, written as it is said
    tone: str = ""               # light tone direction for the voice, usually empty


class Segment(BaseModel):
    """One chapter of the episode (intro, one paper, outro)."""

    title: str
    paper_id: str | None = None
    turns: list[Turn]
    anchor_key: str | None = None  # Zotero item the hosts linked this paper to, if any
    abstract_only: bool = False    # written from the abstract (no full text, or refused)
    concepts: list[str] = Field(default_factory=list)  # notions explained here for the first time


class Script(BaseModel):
    episode_title: str
    summary: str                 # 2–3 sentence show notes
    segments: list[Segment]

    def word_count(self) -> int:
        return sum(len(t.text.split()) for s in self.segments for t in s.turns)
