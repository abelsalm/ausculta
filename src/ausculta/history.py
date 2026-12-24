"""data/history.json: what every past episode already showed (its picks and its top 10).

A new episode leaves out
- the papers picked in any earlier episode, and
- the whole top 10 of the other episodes of the same day, so that a second episode made that
  day brings new papers.

It also remembers the notions each episode explained (`concepts`): later episodes only recall them.

The GitHub workflow keeps a copy on the `feed` release; if it is missing, it is rebuilt from
feed.json, which holds the same information.
"""

from __future__ import annotations

import json
from pathlib import Path

from .config import DATA_DIR
from .episodes import parse


def default_path() -> Path:
    return DATA_DIR / "history.json"


def load(path: Path | None = None) -> list[dict]:
    path = path or default_path()
    return json.loads(path.read_text())["episodes"] if path.exists() else []


def save(entries: list[dict], path: Path | None = None) -> None:
    path = path or default_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"episodes": entries}, indent=1, ensure_ascii=False))


def entry(podcast: str, episode: str, title: str, picked: list[dict], top10: list[dict],
          concepts: list[str] | None = None) -> dict:
    short = lambda papers: [{"id": p["id"], "title": p["title"]} for p in papers]
    return {"podcast": podcast, "episode": episode, "title": title,
            "picked": short(picked), "top10": short(top10), "concepts": concepts or []}


def add(entries: list[dict], new: dict) -> list[dict]:
    """Add `new` (or replace the same episode), newest first."""
    key = lambda e: (e["podcast"], e["episode"])
    out = [e for e in entries if key(e) != key(new)] + [new]
    return sorted(out, key=lambda e: (*parse(e["episode"]), e["podcast"]), reverse=True)


def from_feed(feed: dict) -> list[dict]:
    out: list[dict] = []
    for e in feed.get("episodes", []):
        out = add(out, entry(e["podcast"], e["episode"], e["title"], e["papers"], e.get("top10") or []))
    return out


def shown_ids(entries: list[dict], podcast: str, episode: str) -> set[str]:
    """Papers that `episode` must leave out (its own earlier version doesn't count)."""
    day = parse(episode)[0]
    out: set[str] = set()
    for e in entries:
        if e["podcast"] != podcast or e["episode"] == episode:
            continue
        out |= {p["id"] for p in e["picked"]}
        if parse(e["episode"])[0] == day:
            out |= {p["id"] for p in e["top10"]}
    return out


def known_concepts(entries: list[dict], podcast: str, episode: str, limit: int = 120) -> list[str]:
    """Notions explained in earlier episodes, the most recent first."""
    out: dict[str, None] = {}
    for e in entries:
        if e["podcast"] == podcast and parse(e["episode"]) < parse(episode):
            out.update(dict.fromkeys(e.get("concepts") or []))
    return list(out)[:limit]
