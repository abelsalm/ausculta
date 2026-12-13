from ausculta.sources.arxiv import parse_api, parse_rss

RSS = """<?xml version='1.0' encoding='UTF-8'?>
<rss xmlns:arxiv="http://arxiv.org/schemas/atom" xmlns:dc="http://purl.org/dc/elements/1.1/" version="2.0">
<channel><title>q-bio.BM updates on arXiv.org</title>
<item>
  <title>A Great Protein Paper</title>
  <link>https://arxiv.org/abs/2612.00001</link>
  <description>arXiv:2612.00001v1 Announce Type: new
Abstract: We fold   proteins
 faster.</description>
  <guid isPermaLink="false">oai:arXiv.org:2612.00001v1</guid>
  <category>q-bio.BM</category>
  <category>cs.LG</category>
  <arxiv:announce_type>new</arxiv:announce_type>
  <dc:creator>Ada Lovelace, Alan Turing</dc:creator>
</item>
<item>
  <title>An Old Paper, New Version</title>
  <link>https://arxiv.org/abs/2401.00002</link>
  <description>arXiv:2401.00002v3 Announce Type: replace
Abstract: Updated.</description>
  <arxiv:announce_type>replace</arxiv:announce_type>
  <dc:creator>Someone</dc:creator>
</item>
</channel></rss>"""

API = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
<entry>
  <id>http://arxiv.org/abs/2612.17340v1</id>
  <published>2026-12-10T18:59:51Z</published>
  <title>Learning Electron
   Densities</title>
  <summary>All ground-state properties...</summary>
  <author><name>A. Author</name></author>
  <author><name>B. Author</name></author>
  <link href="https://arxiv.org/abs/2612.17340v1" rel="alternate" type="text/html"/>
  <link href="https://arxiv.org/pdf/2612.17340v1" rel="related" type="application/pdf" title="pdf"/>
  <category term="q-bio.BM" scheme="http://arxiv.org/schemas/atom"/>
</entry>
</feed>"""


def test_parse_rss():
    papers = parse_rss(RSS)
    assert len(papers) == 2
    p = papers[0]
    assert p.id == "2612.00001"
    assert p.title == "A Great Protein Paper"
    assert p.abstract == "We fold proteins faster."
    assert p.authors == ["Ada Lovelace", "Alan Turing"]
    assert p.categories == ["q-bio.BM", "cs.LG"]
    assert p.announce_type == "new"
    assert papers[1].announce_type == "replace"


def test_parse_api():
    (p,) = parse_api(API)
    assert p.id == "2612.17340"
    assert p.title == "Learning Electron Densities"
    assert p.authors == ["A. Author", "B. Author"]
    assert p.pdf_url == "https://arxiv.org/pdf/2612.17340v1"
    assert p.categories == ["q-bio.BM"]


def test_get_retries_on_429(monkeypatch):
    import httpx

    from ausculta.sources import arxiv

    answers = [httpx.Response(429, request=httpx.Request("GET", "https://x")),
               httpx.Response(200, text="ok", request=httpx.Request("GET", "https://x"))]
    monkeypatch.setattr(arxiv.httpx, "get", lambda *a, **k: answers.pop(0))
    slept = []
    monkeypatch.setattr(arxiv.time, "sleep", slept.append)
    assert arxiv._get("https://x") == "ok" and slept == [15]
