from ausculta.sources import doi
from ausculta.zotero import ZItem


def test_normalize_and_is_doi():
    assert doi.normalize("https://doi.org/10.1103/PRXLife.2.013016") == "10.1103/prxlife.2.013016"
    assert doi.normalize("doi:10.1101/X") == "10.1101/x"
    assert doi.is_doi("10.1534/genetics.114.171850") and not doi.is_doi("2302.00482")


def test_zotero_first_prefers_item_with_abstract():
    items = [ZItem(key="A", title="Web page", url="https://x.org/10.1/abc"),
             ZItem(key="B", title="Paper", abstract="Real abstract.", doi="10.1/ABC",
                   first_author="Smith")]
    [p] = doi.fetch_by_dois(["10.1/abc"], items)
    assert p.title == "Paper" and p.abstract == "Real abstract." and p.label == "doi:10.1/abc"


def test_title_only_fallback(monkeypatch):
    monkeypatch.setattr(doi, "_from_semantic_scholar", lambda d, c: None)
    monkeypatch.setattr(doi.time, "sleep", lambda s: None)
    [p] = doi.fetch_by_dois(["10.1/xyz"], [ZItem(key="A", title="Only a title", doi="10.1/xyz")])
    assert p.title == "Only a title" and p.abstract == ""
