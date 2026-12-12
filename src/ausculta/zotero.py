"""Anchors: link each picked paper to the closest paper of your Zotero library.

While listening, "this connects to <a paper you know>" gives you an anchor.
Matching is local and free: the picked paper and every library item are
embedded with the same model as the filter (title + abstract), and the most
similar library item is kept if its cosine similarity reaches a threshold.

Library access, in order:
  1. Zotero's local API (Zotero running, Settings → Advanced → "Allow other
     applications on this computer to communicate with Zotero");
  2. a read-only copy of zotero.sqlite (works when Zotero is closed);
  3. the last snapshot saved in data/zotero_library.json.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import tempfile
from pathlib import Path

import httpx
import numpy as np
from pydantic import BaseModel

from .config import DATA_DIR, FilterCfg, ZoteroCfg
from .models import Anchor, Paper
from .store import Store

log = logging.getLogger(__name__)

SNAPSHOT = DATA_DIR / "zotero_library.json"
SKIP_TYPES = {"attachment", "note", "annotation"}


class ZItem(BaseModel):
    key: str
    version: int = 0
    title: str
    abstract: str = ""
    first_author: str | None = None
    year: str | None = None
    doi: str | None = None
    url: str | None = None


def _year(date: str | None) -> str | None:
    m = re.search(r"(19|20)\d{2}", date or "")
    return m.group(0) if m else None


def _norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


# ── Library access ───────────────────────────────────────────────────────────

WEB_API = "https://api.zotero.org/users/{user_id}"


def load_from_api(api_url: str, api_key: str | None = None) -> list[ZItem]:
    """Zotero's local API (desktop app) or web API (zotero.org, needs a key): same format."""
    headers = {"Zotero-API-Version": "3"}
    if api_key:
        headers["Zotero-API-Key"] = api_key
    items, start = [], 0
    while True:
        resp = httpx.get(f"{api_url}/items/top", params={"limit": 100, "start": start, "format": "json"},
                         headers=headers, timeout=30)
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            break
        for it in batch:
            d = it["data"]
            if d.get("itemType") in SKIP_TYPES or not d.get("title"):
                continue
            creators = d.get("creators") or []
            first = creators[0].get("lastName") or creators[0].get("name") if creators else None
            items.append(ZItem(key=d["key"], version=d.get("version", 0), title=d["title"],
                               abstract=d.get("abstractNote", ""), first_author=first,
                               year=_year(d.get("date")), doi=d.get("DOI"), url=d.get("url")))
        start += len(batch)
    return items


def load_from_sqlite(db_path: Path) -> list[ZItem]:
    """Read a copy of zotero.sqlite (Zotero locks the original while it runs)."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "zotero.sqlite"
        shutil.copy2(db_path, copy)
        conn = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
        rows = conn.execute("""
            SELECT i.itemID, i.key, i.version, f.fieldName, v.value
            FROM items i
            JOIN itemTypes t ON t.itemTypeID = i.itemTypeID
            JOIN itemData d ON d.itemID = i.itemID
            JOIN fields f ON f.fieldID = d.fieldID
            JOIN itemDataValues v ON v.valueID = d.valueID
            WHERE t.typeName NOT IN ('attachment', 'note', 'annotation')
              AND i.itemID NOT IN (SELECT itemID FROM deletedItems)
              AND f.fieldName IN ('title', 'abstractNote', 'date', 'DOI', 'url')
        """).fetchall()
        authors = dict(conn.execute("""
            SELECT ic.itemID, COALESCE(NULLIF(c.lastName, ''), c.firstName)
            FROM itemCreators ic JOIN creators c ON c.creatorID = ic.creatorID
            WHERE ic.orderIndex = 0
        """).fetchall())
        conn.close()
    by_id: dict[int, dict] = {}
    for item_id, key, version, field, value in rows:
        by_id.setdefault(item_id, {"key": key, "version": version})[field] = value
    return [ZItem(key=d["key"], version=d["version"], title=d["title"],
                  abstract=d.get("abstractNote", ""), first_author=authors.get(iid),
                  year=_year(d.get("date")), doi=d.get("DOI"), url=d.get("url"))
            for iid, d in by_id.items() if d.get("title")]


def load_library(cfg: ZoteroCfg, say=print) -> list[ZItem]:
    """Your library, from the first source that works:

    zotero.org web API (if ZOTERO_API_KEY and ZOTERO_USER_ID are set, e.g. in GitHub Actions)
    → the desktop app's local API → a read-only copy of zotero.sqlite → the last snapshot.
    """
    loaders = []
    key, user = os.environ.get("ZOTERO_API_KEY"), os.environ.get("ZOTERO_USER_ID")
    if key and user:
        loaders.append(("web API", lambda: load_from_api(WEB_API.format(user_id=user), key)))
    loaders += [("local API", lambda: load_from_api(cfg.api_url)),
                ("sqlite copy", lambda: load_from_sqlite(Path(cfg.sqlite_path).expanduser()))]
    for name, loader in loaders:
        try:
            items = loader()
            if items:
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                SNAPSHOT.write_text(json.dumps([i.model_dump() for i in items]))
                say(f"[anchor] Zotero library: {len(items)} items via {name}")
                return items
        except Exception as e:  # noqa: BLE001 — try the next access method
            log.info("Zotero %s unavailable: %s", name, e)
    if SNAPSHOT.exists():
        items = [ZItem(**d) for d in json.loads(SNAPSHOT.read_text())]
        say(f"[anchor] Zotero unavailable; using the last snapshot ({len(items)} items)")
        return items
    say("[anchor] Zotero unavailable and no snapshot; skipping anchors")
    return []


# ── Matching ─────────────────────────────────────────────────────────────────

def _library_vectors(items: list[ZItem], fcfg: FilterCfg, store: Store) -> np.ndarray:
    from .rank.embed import embed_texts

    key = f"zotero:{fcfg.embedding_model}@{fcfg.max_seq_length}"
    ids = [f"{i.key}:{i.version}" for i in items]
    cached = store.get_embeddings(key, ids)
    todo = [(iid, i) for iid, i in zip(ids, items) if iid not in cached]
    if todo:
        vecs = embed_texts([f"{i.title} [SEP] {i.abstract}" for _, i in todo], fcfg)
        fresh = {iid: v for (iid, _), v in zip(todo, vecs)}
        store.put_embeddings(key, fresh)
        cached.update(fresh)
    return np.stack([cached[iid] for iid in ids])


def match(papers: list[Paper], items: list[ZItem], fcfg: FilterCfg, zcfg: ZoteroCfg,
          store: Store) -> dict[str, list[Anchor]]:
    """Candidate anchors per paper: its nearest library items above `min_similarity`.

    Embedding similarity alone does not separate genuine links from coincidences
    (see README), so this only *proposes* up to `top_k` candidates; the script
    writer, which reads the full paper, keeps at most one genuine link.
    A library item that *is* the picked paper (same DOI/URL/title) is returned
    first with same_paper=True.
    """
    from .rank.embed import embed_papers

    if not papers or not items:
        return []
    lib = _library_vectors(items, fcfg, store)
    sims = embed_papers(papers, fcfg, store) @ lib.T          # (n_papers, n_items)
    out: dict[str, list[Anchor]] = {}
    for p, row in zip(papers, sims):
        cands: list[Anchor] = []
        for j in np.argsort(-row)[: zcfg.top_k + 3]:
            it = items[j]
            is_same = bool((it.doi and it.doi.lower() in (p.id.lower(), p.url.lower()))
                           or (it.url and p.id in it.url)
                           or _norm_title(it.title) == _norm_title(p.title))
            if not is_same and (row[j] < zcfg.min_similarity
                                or sum(not c.same_paper for c in cands) >= zcfg.top_k):
                continue
            a = Anchor(paper_id=p.id, zotero_key=it.key, title=it.title,
                       first_author=it.first_author, year=it.year, abstract=it.abstract,
                       similarity=round(float(row[j]), 4), same_paper=is_same)
            cands.insert(0, a) if is_same else cands.append(a)
        if cands:
            out[p.id] = cands
    return out
