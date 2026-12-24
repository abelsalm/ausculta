"""Your ratings of top 10 papers: "underrated" or "overrated" (the buttons in the iPhone app).

data/ratings.json, published on the `feed` release:
    {"ratings": [{"id", "title", "rating": "under"|"over", "score", "date"}]}, newest first

The app sends all its ratings at once to the `ratings` workflow, which merges them here; a
rating taken back is sent as null. Standard library only, so that the workflow needs no install:

    CHANGES='{"2612.00001": "under", "10.1101/x": null}' \
        PYTHONPATH=src python3 -m ausculta.ratings --feed feed.json --file ratings.json
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date
from pathlib import Path

VALUES = ("under", "over")
IN_PROMPT = 30   # the latest ratings are shown to the reranker


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text())["ratings"] if path.exists() else []


def merge(ratings: list[dict], changes: dict, feed: dict, today: str) -> list[dict]:
    """Apply {paper id: "under" | "over" | None}. Papers that were never in a top 10 are ignored."""
    known = {t["id"]: t for e in reversed(feed.get("episodes", [])) for t in e.get("top10") or []}
    out = {r["id"]: r for r in ratings}
    for pid, value in changes.items():
        if value is None:
            out.pop(pid, None)
        elif value not in VALUES:
            raise ValueError(f"rating must be one of {VALUES} or null")
        elif pid in known and out.get(pid, {}).get("rating") != value:
            t = known[pid]
            out[pid] = {"id": pid, "title": t["title"], "rating": value, "score": t["score"], "date": today}
    return sorted(out.values(), key=lambda r: r["date"], reverse=True)


def prompt_lines(ratings: list[dict]) -> list[str]:
    """What the reranker is told about past ratings."""
    if not ratings:
        return []
    lines = ["", "# The researcher's opinion on earlier scores",
             "They found these papers underrated or overrated. Learn what they value from it, and "
             "score similar papers higher or lower."]
    lines += [f"- {'UNDERRATED' if r['rating'] == 'under' else 'OVERRATED'} (scored {r['score']:g}/10): "
              f"{r['title']}" for r in ratings[:IN_PROMPT]]
    return lines


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed", type=Path, required=True)
    ap.add_argument("--file", type=Path, required=True)
    a = ap.parse_args()
    changes = json.loads(os.environ["CHANGES"])
    if not isinstance(changes, dict):
        raise SystemExit("CHANGES must be a JSON object")
    merged = merge(load(a.file), changes, json.loads(a.feed.read_text()), date.today().isoformat())
    a.file.write_text(json.dumps({"ratings": merged}, indent=1, ensure_ascii=False))
    print(f"{len(merged)} rating(s)")


if __name__ == "__main__":
    main()
