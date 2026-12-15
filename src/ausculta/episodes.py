"""Episode ids: the day ("2026-12-14"), then "2026-12-14-2", "-3"… for more episodes that day.

Also decides what a GitHub Actions run should make. Standard library only, so that the workflow
can call it before installing anything:

    PYTHONPATH=src python3 -m ausculta.episodes --podcast phd --feed feed.json [--only-if-missing]

prints `episode=<id>` and `skip=true|false` (the format of $GITHUB_OUTPUT).
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date
from pathlib import Path

_ID = re.compile(r"(\d{4}-\d{2}-\d{2})(?:-([2-9]|[1-9]\d+))?")


def parse(episode: str) -> tuple[str, int]:
    """'2026-12-14-2' → ('2026-12-14', 2); the first episode of a day is number 1."""
    m = _ID.fullmatch(episode)
    if not m:
        raise ValueError(f"episode id must look like 2026-12-14 or 2026-12-14-2, not {episode!r}")
    date.fromisoformat(m.group(1))
    return m.group(1), int(m.group(2) or 1)


def make(day: str, number: int) -> str:
    return day if number == 1 else f"{day}-{number}"


def next_id(day: str, existing: list[str]) -> str:
    """The first id after today's last episode (the day itself when there is none)."""
    numbers = [n for d, n in map(parse, existing) if d == day]
    return make(day, max(numbers, default=0) + 1)


def plan(day: str, existing: list[str], asked: str = "", only_if_missing: bool = False) -> tuple[str, bool]:
    """(episode id, skip). An id asked for explicitly is (re)made, replacing the old one."""
    if asked:
        parse(asked)
        return asked, False
    new = next_id(day, existing)
    return new, only_if_missing and new != day


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--podcast", required=True)
    ap.add_argument("--feed", type=Path, required=True)
    ap.add_argument("--day", default=date.today().isoformat())
    ap.add_argument("--episode", default="")
    ap.add_argument("--only-if-missing", action="store_true")
    a = ap.parse_args()
    feed = json.loads(a.feed.read_text()) if a.feed.exists() else {}
    existing = [e["episode"] for e in feed.get("episodes", []) if e.get("podcast") == a.podcast]
    episode, skip = plan(a.day, existing, a.episode.strip(), a.only_if_missing)
    print(f"episode={episode}\nskip={str(skip).lower()}")


if __name__ == "__main__":
    main()
