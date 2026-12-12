"""Title + abstract of a paper given by DOI (used for the profile's key papers).

Sources, in order:
1. your Zotero library (matched by DOI, or by a URL containing the DOI), if the item
   has an abstract — offline, and these are papers you chose;
2. the bioRxiv API, for bioRxiv DOIs (prefixes 10.1101/ and 10.64898/);
3. Semantic Scholar (free API, no key), which has abstracts for most journals;
4. otherwise the Zotero title alone (still useful for the profile vector).
"""

from __future__ import annotations

import logging
import time

import httpx

from ..models import Paper
from .arxiv import USER_AGENT
from .biorxiv import parse_record

log = logging.getLogger(__name__)

BIORXIV_PREFIXES = ("10.1101/", "10.64898/")


def normalize(entry: str) -> str:
    """'doi:10.X/Y', 'https://doi.org/10.X/Y' → '10.X/Y' (lower-case)."""
    e = entry.strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "doi.org/", "doi:", "DOI:"):
        if e.lower().startswith(prefix.lower()):
            e = e[len(prefix):]
    return e.lower()


def is_doi(entry: str) -> bool:
    return normalize(entry).startswith("10.")


def _from_zotero(doi: str, items) -> tuple[Paper | None, str | None]:
    """(paper with abstract, or None; title found in Zotero, or None)."""
    hits = [i for i in items
            if (i.doi and i.doi.lower() == doi) or (i.url and doi in i.url.lower())]
    hits.sort(key=lambda i: len(i.abstract), reverse=True)
    if not hits:
        return None, None
    i = hits[0]
    if not i.abstract:
        return None, i.title
    return Paper(id=doi, title=i.title, abstract=i.abstract, url=f"https://doi.org/{doi}",
                 authors=[i.first_author] if i.first_author else [], source="doi"), i.title


def _from_biorxiv(doi: str, client: httpx.Client) -> Paper | None:
    r = client.get(f"https://api.biorxiv.org/details/biorxiv/{doi}")
    r.raise_for_status()
    coll = r.json().get("collection") or []
    if not coll:
        return None
    p = parse_record(coll[-1])
    return p.model_copy(update={"id": doi})


def _from_semantic_scholar(doi: str, client: httpx.Client) -> Paper | None:
    r = client.get(f"https://api.semanticscholar.org/graph/v1/paper/DOI:{doi}",
                   params={"fields": "title,abstract,authors,year"})
    if r.status_code == 404:
        return None
    r.raise_for_status()
    d = r.json()
    if not d.get("abstract"):
        return None
    return Paper(id=doi, title=d["title"], abstract=d["abstract"], url=f"https://doi.org/{doi}",
                 authors=[a["name"] for a in d.get("authors", [])], source="doi")


def fetch_by_dois(dois: list[str], zotero_items=()) -> list[Paper]:
    out = []
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=30,
                      follow_redirects=True) as client:
        for raw in dois:
            doi = normalize(raw)
            paper, title = _from_zotero(doi, zotero_items)
            sources = []
            if doi.startswith(BIORXIV_PREFIXES):
                sources.append(_from_biorxiv)
            sources.append(_from_semantic_scholar)
            for fn in sources if paper is None else []:
                try:
                    paper = fn(doi, client)
                except httpx.HTTPError as e:
                    log.warning("key paper %s: %s failed (%s)", doi, fn.__name__, e)
                time.sleep(1)
                if paper:
                    break
            if paper is None and title:
                paper = Paper(id=doi, title=title, abstract="", url=f"https://doi.org/{doi}",
                              source="doi")
            if paper is None:
                log.warning("key paper %s: not found anywhere, skipped", doi)
            else:
                out.append(paper)
    return out
