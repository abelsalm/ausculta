from ausculta.sources.fulltext import html_to_text, truncate_words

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


def test_truncate_words():
    assert truncate_words("a b c", 5) == "a b c"
    assert truncate_words("a b c d e f", 3).startswith("a b c\n\n[")
