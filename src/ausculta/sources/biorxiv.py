"""bioRxiv source: new preprints of chosen subject areas, via api.biorxiv.org.

bioRxiv posts every day, weekends included. Only first versions (new preprints)
are kept; revisions of older preprints are dropped. Full text: from the PDF
(see fulltext.py); on the first days the HTML page only has the abstract, as
do bioRxiv's RSS feeds.
"""

from __future__ import annotations

import re
import time
from datetime import date, timedelta

import httpx

from ..models import Paper
from .arxiv import USER_AGENT

API = "https://api.biorxiv.org/details/biorxiv/{start}/{end}/{cursor}"
DELAY_S = 1.0


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def parse_record(r: dict) -> Paper:
    doi, version = r["doi"], r.get("version", "1")
    authors = [a.strip() for a in (r.get("authors") or "").split(";") if a.strip()]
    return Paper(
        id=doi,
        title=_clean(r.get("title", "")),
        authors=authors,
        abstract=_clean(r.get("abstract", "")),
        categories=[r.get("category", "")],
        url=f"https://www.biorxiv.org/content/{doi}v{version}",
        pdf_url=f"https://www.biorxiv.org/content/{doi}v{version}.full.pdf",
        published=r.get("date"),
        source="biorxiv",
        announce_type="new" if version == "1" else "replace",
    )


def fetch_window(categories: list[str], days: int, today: date | None = None) -> list[Paper]:
    """First-version preprints posted in the last `days` days, for each subject area.

    Category names are bioRxiv's subject areas, e.g. "bioinformatics",
    "developmental biology" (spaces or underscores both work).
    """
    end = today or date.today()
    start = end - timedelta(days=days)
    papers: dict[str, Paper] = {}
    for cat in categories:
        cursor = 0
        while True:
            resp = httpx.get(
                API.format(start=start.isoformat(), end=end.isoformat(), cursor=cursor),
                params={"category": cat.replace(" ", "_")},
                headers={"User-Agent": USER_AGENT}, timeout=60,
            )
            resp.raise_for_status()
            data = resp.json()
            batch = data.get("collection") or []
            for r in batch:
                p = parse_record(r)
                if p.announce_type == "new" and p.title:
                    papers.setdefault(p.id, p)
            msg = (data.get("messages") or [{}])[0]
            total = int(msg.get("total", 0) or 0)
            cursor += len(batch)
            if not batch or cursor >= total:
                break
            time.sleep(DELAY_S)
        time.sleep(DELAY_S)
    return list(papers.values())
