"""bioRxiv record parsing, Zotero anchor matching and the anchor prompt (no network)."""

import numpy as np

from ausculta import zotero
from ausculta.config import FilterCfg, ZoteroCfg
from ausculta.models import Anchor, Paper
from ausculta.script.writer import anchor_lines
from ausculta.sources.biorxiv import parse_record

RECORD = {
    "title": "Retinoic acid  oppositely regulates development", "authors": "Guy, B.; Santiago, C. P.; ",
    "doi": "10.64898/2026.12.05.771628", "date": "2026-12-09", "version": "1",
    "category": "developmental biology", "abstract": "Retinoic acid (RA) signaling…",
}


def test_parse_biorxiv_record():
    p = parse_record(RECORD)
    assert p.id == "10.64898/2026.12.05.771628"
    assert p.source == "biorxiv" and p.announce_type == "new"
    assert p.title == "Retinoic acid oppositely regulates development"
    assert p.authors == ["Guy, B.", "Santiago, C. P."]
    assert p.pdf_url.endswith("771628v1.full.pdf")
    assert p.safe_id == "10.64898_2026.12.05.771628"
    assert parse_record({**RECORD, "version": "2"}).announce_type == "replace"


def _items():
    return [
        zotero.ZItem(key="AAA", title="Diffusion for graphs", abstract="x", first_author="Vignac", year="2023"),
        zotero.ZItem(key="BBB", title="Unrelated thing", abstract="y"),
        zotero.ZItem(key="CCC", title="The Picked Paper!", abstract="z", doi="10.1/abc"),
    ]


def test_match_proposes_candidates_and_detects_same_paper(monkeypatch, tmp_path):
    from ausculta.store import Store

    papers = [Paper(id="10.1/abc", title="The picked paper", abstract="a", url="u", source="biorxiv"),
              Paper(id="2612.00002", title="Other", abstract="b", url="u2")]
    # library vectors: AAA, BBB, CCC ; paper vectors chosen to give known similarities
    lib = np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=np.float32)
    pv = np.array([[0.9, 0.1, 0.95], [0.5, 0.79, 0.0]], dtype=np.float32)
    monkeypatch.setattr(zotero, "_library_vectors", lambda items, f, s: lib)
    import ausculta.rank.embed as embed
    monkeypatch.setattr(embed, "embed_papers", lambda ps, f, s=None: pv)
    out = zotero.match(papers, _items(), FilterCfg(), ZoteroCfg(min_similarity=0.8, top_k=3),
                       Store(tmp_path / "db.sqlite"))
    first = out["10.1/abc"]
    assert first[0].same_paper and first[0].zotero_key == "CCC"
    assert [a.zotero_key for a in first[1:]] == ["AAA"]      # BBB below threshold
    assert "2612.00002" not in out                            # best is 0.79 < 0.8


def test_anchor_lines():
    a = Anchor(paper_id="p", zotero_key="AAA", title="Diffusion for graphs", first_author="Vignac",
               year="2023", similarity=0.84)
    text = "\n".join(anchor_lines([a]))
    assert "key AAA" in text and "Vignac 2023" in text and "anchor_key" in text
    assert "null" in "\n".join(anchor_lines([]))
    same = Anchor(paper_id="p", zotero_key="CCC", title="T", similarity=1.0, same_paper=True)
    assert "already in the listener's library" in "\n".join(anchor_lines([same]))


def test_load_library_prefers_web_api_with_key(monkeypatch, tmp_path):
    from ausculta import zotero
    from ausculta.config import ZoteroCfg

    calls = []

    class Resp:
        def __init__(self, data):
            self._d = data

        def raise_for_status(self):
            pass

        def json(self):
            return self._d

    def fake_get(url, params, headers, timeout):
        calls.append((url, headers.get("Zotero-API-Key")))
        if params["start"] > 0:
            return Resp([])
        return Resp([{"data": {"key": "K1", "version": 3, "itemType": "journalArticle",
                               "title": "A paper", "abstractNote": "Abs", "date": "2024",
                               "creators": [{"lastName": "Smith"}]}}])

    monkeypatch.setattr(zotero.httpx, "get", fake_get)
    monkeypatch.setattr(zotero, "SNAPSHOT", tmp_path / "snap.json")
    monkeypatch.setattr(zotero, "DATA_DIR", tmp_path)
    monkeypatch.setenv("ZOTERO_API_KEY", "secret")
    monkeypatch.setenv("ZOTERO_USER_ID", "123")
    items = zotero.load_library(ZoteroCfg(), say=lambda *_: None)
    assert [i.title for i in items] == ["A paper"] and items[0].first_author == "Smith"
    assert calls[0] == ("https://api.zotero.org/users/123/items/top", "secret")
