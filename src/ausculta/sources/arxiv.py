"""arXiv source: daily RSS announcements, with an API fallback for weekends.

- RSS (rss.arxiv.org): the papers announced today. arXiv announces Sunday to
  Thursday evenings (US Eastern), so the feed is empty on Saturday and Sunday.
- API (export.arxiv.org): papers submitted in a date window. Used when the RSS
  feed is empty, or on demand. arXiv asks for at most one request every 3 s.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timedelta, timezone

import feedparser
import httpx

from ..models import Paper

log = logging.getLogger(__name__)

RSS_URL = "https://rss.arxiv.org/rss/{cats}"
API_URL = "https://export.arxiv.org/api/query"
USER_AGENT = "ausculta/0.1 (personal research podcast)"
API_DELAY_S = 3.0
API_PAGE = 200

_ID_RE = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")
_last_api_call = 0.0


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _arxiv_id(text: str) -> str | None:
    m = _ID_RE.search(text or "")
    return m.group(1) if m else None


RETRY_WAITS_S = (15, 45, 90, 180)  # waits after "429 too many requests" / 5xx answers


def _get(url: str, params: dict | None = None, waits=RETRY_WAITS_S) -> str:
    """GET with retries: arXiv throttles shared IPs (e.g. GitHub's runners) with 429/503."""
    for attempt in range(len(waits) + 1):
        resp = httpx.get(url, params=params, headers={"User-Agent": USER_AGENT},
                         timeout=60, follow_redirects=True)
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < len(waits):
            retry_after = resp.headers.get("Retry-After", "")
            wait = int(retry_after) if retry_after.isdigit() else waits[attempt]
            log.warning("arXiv answered %s; retrying in %s s", resp.status_code, wait)
            time.sleep(min(wait, 300))
            continue
        resp.raise_for_status()
        return resp.text
    raise AssertionError("unreachable")


def _api_get(params: dict) -> str:
    """Rate-limited call to the arXiv API."""
    global _last_api_call
    wait = API_DELAY_S - (time.monotonic() - _last_api_call)
    if wait > 0:
        time.sleep(wait)
    try:
        return _get(API_URL, params)
    finally:
        _last_api_call = time.monotonic()


# ── RSS ──────────────────────────────────────────────────────────────────────

def parse_rss(xml: str) -> list[Paper]:
    feed = feedparser.parse(xml)
    papers = []
    for e in feed.entries:
        pid = _arxiv_id(e.get("id", "")) or _arxiv_id(e.get("link", ""))
        if not pid:
            continue
        desc = e.get("summary", "")
        announce = e.get("arxiv_announce_type")
        if not announce:
            m = re.search(r"Announce Type:\s*(\S+)", desc)
            announce = m.group(1) if m else None
        abstract = desc.split("Abstract:", 1)[1] if "Abstract:" in desc else desc
        authors = [a.strip() for a in e.get("author", "").split(",") if a.strip()]
        papers.append(Paper(
            id=pid,
            title=_clean(e.get("title", "")),
            authors=authors,
            abstract=_clean(abstract),
            categories=[t["term"] for t in e.get("tags", [])],
            url=f"https://arxiv.org/abs/{pid}",
            pdf_url=f"https://arxiv.org/pdf/{pid}",
            published=e.get("published"),
            announce_type=announce,
        ))
    return papers


def fetch_rss(categories: list[str]) -> list[Paper]:
    """Today's announcements for all categories (one combined request).

    "replace" entries (new versions of old papers) are dropped.
    """
    xml = _get(RSS_URL.format(cats="+".join(categories)))
    return [p for p in parse_rss(xml) if p.announce_type in (None, "new", "cross")]


# ── API ──────────────────────────────────────────────────────────────────────

def parse_api(xml: str) -> list[Paper]:
    feed = feedparser.parse(xml)
    papers = []
    for e in feed.entries:
        pid = _arxiv_id(e.get("id", ""))
        if not pid:
            continue
        pdf = next((l["href"] for l in e.get("links", []) if l.get("title") == "pdf"), None)
        papers.append(Paper(
            id=pid,
            title=_clean(e.get("title", "")),
            authors=[a.get("name", "") for a in e.get("authors", [])],
            abstract=_clean(e.get("summary", "")),
            categories=[t["term"] for t in e.get("tags", [])],
            url=f"https://arxiv.org/abs/{pid}",
            pdf_url=pdf or f"https://arxiv.org/pdf/{pid}",
            published=e.get("published"),
        ))
    return papers


def fetch_api_window(categories: list[str], days: int, max_per_category: int = 400,
                     now: datetime | None = None) -> list[Paper]:
    """Papers submitted in the last `days` days, per category."""
    now = now or datetime.now(timezone.utc)
    start = (now - timedelta(days=days)).strftime("%Y%m%d%H%M")
    end = now.strftime("%Y%m%d%H%M")
    papers: dict[str, Paper] = {}
    for cat in categories:
        fetched = 0
        while fetched < max_per_category:
            n = min(API_PAGE, max_per_category - fetched)
            xml = _api_get({
                "search_query": f"cat:{cat} AND submittedDate:[{start} TO {end}]",
                "start": fetched,
                "max_results": n,
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            })
            batch = parse_api(xml)
            for p in batch:
                papers.setdefault(p.id, p)
            fetched += len(batch)
            if len(batch) < n:
                break
    return list(papers.values())


def fetch_by_ids(ids: list[str]) -> list[Paper]:
    """Metadata for specific papers (used for the profile's key papers)."""
    if not ids:
        return []
    out = []
    for i in range(0, len(ids), 100):
        chunk = ids[i:i + 100]
        out += parse_api(_api_get({"id_list": ",".join(chunk), "max_results": len(chunk)}))
    return out


# ── Entry point ──────────────────────────────────────────────────────────────

def fetch(categories: list[str], mode: str = "auto", lookback_days: int = 3,
          max_per_category: int = 400) -> tuple[list[Paper], str]:
    """Return (papers, how) where `how` says which method produced them."""
    if mode in ("auto", "rss"):
        papers = fetch_rss(categories)
        if papers or mode == "rss":
            return papers, "rss"
    return fetch_api_window(categories, lookback_days, max_per_category), f"api:{lookback_days}d"
