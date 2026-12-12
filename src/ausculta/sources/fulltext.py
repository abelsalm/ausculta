"""Full text of a chosen paper, as plain text an LLM can read.

Prefers arXiv's HTML rendering (arxiv.org/html/<id>, available for most LaTeX
submissions): clean sections, and math is kept as its LaTeX source. Falls back
to text extraction from the PDF.
"""

from __future__ import annotations

import io
import re

import httpx
from bs4 import BeautifulSoup
from pypdf import PdfReader

from ..models import Paper
from .arxiv import USER_AGENT

_DROP_SECTIONS = re.compile(r"^(references|bibliography|acknowledg|appendix|supplementary)", re.I)


def _download(url: str) -> httpx.Response:
    resp = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=90, follow_redirects=True)
    resp.raise_for_status()
    return resp


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "lxml")
    article = soup.find("article") or soup.body or soup
    # Math: keep the LaTeX source instead of MathML soup.
    for m in article.find_all("math"):
        alt = m.get("alttext")
        m.replace_with(f" ${alt}$ " if alt else " ")
    for sel in ["section.ltx_bibliography", ".ltx_appendix", "nav", "footer", "header", ".ltx_page_footer",
                ".ltx_authors", "figure img", "script", "style"]:
        for el in article.select(sel):
            el.decompose()
    # Drop acknowledgements / reference sections found by heading.
    for sec in article.find_all("section"):
        h = sec.find(re.compile("^h[1-6]$"))
        if h and _DROP_SECTIONS.match(re.sub(r"^[\d.\s]+", "", h.get_text(" ", strip=True))):
            sec.decompose()
    blocks = []
    for el in article.find_all(["h1", "h2", "h3", "h4", "p", "figcaption", "li"]):
        if el.find_parent(["p", "li", "figcaption"]):
            continue  # nested; the parent already includes this text
        text = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        if not text:
            continue
        if el.name.startswith("h"):
            blocks.append(f"\n## {text}")
        elif el.name == "figcaption":
            blocks.append(f"[{text}]")
        else:
            blocks.append(text)
    return "\n".join(blocks).strip()


def pdf_to_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    # Cut the reference list if we can find it.
    m = re.search(r"\n\s*(References|REFERENCES|Bibliography)\s*\n", text)
    return (text[: m.start()] if m and m.start() > len(text) * 0.4 else text).strip()


def truncate_words(text: str, max_words: int) -> str:
    words = text.split(" ")
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]) + "\n\n[…full text truncated…]"


def _from_pdf(url: str, max_words: int) -> str | None:
    try:
        resp = _download(url)
        if not resp.content.startswith(b"%PDF"):
            return None  # e.g. a bot-check page instead of the PDF
        text = pdf_to_text(resp.content)
        return truncate_words(text, max_words) if len(text.split()) > 800 else None
    except Exception:  # network errors, and pypdf raises many types on odd PDFs
        return None


def get_fulltext(paper: Paper, max_words: int = 12000) -> tuple[str, str]:
    """Return (text, method). method is 'html', 'pdf' or 'abstract-only'.

    arXiv: HTML rendering first, PDF as fallback. bioRxiv: PDF (its HTML/XML
    are behind a bot check).
    """
    if paper.source == "arxiv":
        try:
            text = html_to_text(_download(f"https://arxiv.org/html/{paper.id}").text)
            if len(text.split()) > 800:
                return truncate_words(text, max_words), "html"
        except httpx.HTTPError:
            pass
    pdf_url = paper.pdf_url or (f"https://arxiv.org/pdf/{paper.id}" if paper.source == "arxiv" else None)
    if pdf_url and (text := _from_pdf(pdf_url, max_words)):
        return text, "pdf"
    return "", "abstract-only"
