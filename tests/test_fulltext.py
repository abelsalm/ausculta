import httpx

from ausculta.models import Paper
from ausculta.sources import fulltext
from ausculta.sources.fulltext import clean_pdf_text, coverage, fit, html_to_text, split_sections

HTML = """<html><body><article>
<h1 class="ltx_title">My Paper</h1>
<div class="ltx_authors">Secret Author</div>
<section class="ltx_section"><h2>1 Introduction</h2>
<p class="ltx_p">The energy is <math alttext="E=mc^{2}"><mi>E</mi></math> as usual.</p>
<figure><img src="x.png"/><figcaption>Figure 1: A plot.</figcaption></figure>
</section>
<section class="ltx_section"><h2>Acknowledgements</h2><p>Thanks to all.</p></section>
<section class="ltx_bibliography"><h2>References</h2><p>[1] Someone.</p></section>
</article></body></html>"""


def test_html_to_text_keeps_content_and_math():
    text = html_to_text(HTML)
    assert "## My Paper" in text
    assert "## 1 Introduction" in text
    assert "$E=mc^{2}$" in text
    assert "[Figure 1: A plot.]" in text


def test_html_to_text_drops_noise():
    text = html_to_text(HTML)
    assert "Secret Author" not in text
    assert "Thanks to all" not in text
    assert "Someone" not in text


# ── PDF clean-up and section priorities ──────────────────────────────────────

def test_clean_pdf_text_drops_banner_page_and_line_numbers():
    body = [f"line about cells and genes{n}" for n in range(1, 60)]
    body.insert(20, "(which was not certified by peer review) is the author/funder")
    body.insert(30, "12")
    text = clean_pdf_text("\n".join(body))
    assert text.splitlines() == ["line about cells and genes"] * 59


def test_clean_pdf_text_keeps_ordinary_numbers():
    text = "\n".join(["we used 506 genes", "in 11 stages", "with n = 3"] * 30)
    assert clean_pdf_text(text) == text


def _paper(main=100, discussion=20, methods=60):
    return "\n".join(["Title of the paper", "Results", "res " * main, "C. Discussion", "disc " * discussion,
                      "References", "1. Someone. Nature " + "ref " * 50, "Figure 1. A caption.",
                      "Supplementary Figures", "supp " * 40, "3. Results", "supp " * 5,
                      "2 Methods", "supp " * 5, "Methods", "meth " * methods,
                      "Data availability", "On GEO under GSE1.", "Acknowledgements", "thanks"])


def test_fit_drops_references_keeps_the_rest():
    text, shortened = fit(_paper(), 1000)
    assert not shortened
    assert "ref" not in text.replace("references", "") and "thanks" not in text
    assert "A caption." in text and "GSE1" in text
    assert text.count("meth") == 60 and text.count("supp") == 50


def test_fit_cuts_supplement_first_then_methods():
    text, shortened = fit(_paper(), 210)
    assert not shortened and text.count("meth") == 60 and 0 < text.count("supp") < 50
    text, shortened = fit(_paper(), 170)
    assert shortened
    assert text.count("res ") >= 99 and text.count("disc") == 20 and "GSE1" in text
    assert 0 < text.count("meth") < 60 and "supp" not in text.lower()
    assert "shortened here" in text


def test_sentence_is_not_a_heading():
    assert [k for k, _ in split_sections("Intro text\nSupplementary Section S6.\nmore text")] == ["main"]


class _Resp:
    def __init__(self, text="", content=b""):
        self.text, self.content = text, content


def test_get_fulltext_retries_then_falls_back(monkeypatch):
    p = Paper(id="10.1101/x", title="T", abstract="A", url="u", pdf_url="pdf", source="biorxiv")
    calls = []

    def download(url):
        calls.append(url)
        if len(calls) < 3:
            raise httpx.ConnectError("down")
        return _Resp(content=b"%PDF")

    monkeypatch.setattr(fulltext, "_download", download)
    monkeypatch.setattr(fulltext, "pdf_to_text", lambda data: "word " * 900)
    assert fulltext.get_fulltext(p, waits=(0, 0))[1] == "pdf" and len(calls) == 3
    assert fulltext.get_fulltext(p, max_words=850, waits=())[1] == "pdf, shortened"
    monkeypatch.setattr(fulltext, "_download", lambda url: _Resp(content=b"<html>bot check"))
    assert fulltext.get_fulltext(p, waits=(0,)) == ("", "abstract-only")


def test_coverage():
    assert [coverage(m) for m in ("html", "pdf, shortened", "abstract-only")] == ["full", "shortened", "abstract"]


def test_429_waits_as_long_as_told(monkeypatch):
    import httpx

    from ausculta.sources import fulltext as ft
    slept, answers = [], [("53",), ("7",), "word " * 900]
    monkeypatch.setattr(ft.time, "sleep", slept.append)

    def read(url):
        a = answers.pop(0)
        if isinstance(a, tuple):
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("429", request=request, response=httpx.Response(
                429, headers={"Retry-After": a[0]}, request=request))
        return a

    why = []
    assert ft._try(read, "https://x", (10,), why).startswith("word")
    assert slept == [54, 8] and why == ["HTTP 429", "HTTP 429"]


def test_429_gives_up_in_the_end(monkeypatch):
    import httpx

    from ausculta.sources import fulltext as ft
    slept = []
    monkeypatch.setattr(ft.time, "sleep", slept.append)

    def read(url):
        request = httpx.Request("GET", url)
        raise httpx.HTTPStatusError("429", request=request, response=httpx.Response(
            429, headers={"Retry-After": "5"}, request=request))

    assert ft._try(read, "https://x", (10, 30), []) is None
    assert slept == [6] * ft.MAX_TOLD_WAITS + [10, 30]
