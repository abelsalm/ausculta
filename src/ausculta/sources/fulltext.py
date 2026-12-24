"""Full text of a chosen paper, as plain text an LLM can read.

Prefers arXiv's HTML rendering (arxiv.org/html/<id>, available for most LaTeX
submissions): clean sections, and math is kept as its LaTeX source. Falls back
to text extraction from the PDF, cleaned of page banners, line numbers and
references. Papers over the word limit keep their most useful sections (see `fit`).
"""

from __future__ import annotations

import io
import re
import time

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


# ── PDF clean-up ─────────────────────────────────────────────────────────────

# The licence banner bioRxiv stamps on every page.
_BANNER = re.compile(r"not certified by peer review|copyright holder for this preprint|"
                     r"^\s*\.?\s*CC-BY[\w\s.-]*license|available under a\s*$|bioRxiv preprint\s*$", re.I)


def _strip_line_numbers(lines: list[str]) -> list[str]:
    """Remove manuscript line numbers glued to the end or the start of the lines.

    They are recognised by counting: 1, 2, 3… (a few may be missing). Text without line
    numbers is returned unchanged.
    """
    filled = sum(1 for l in lines if l.strip())
    for at_end in (True, False):
        out, expected, hits = [], 1, 0
        for line in lines:
            text = line.strip()
            for n in range(expected, expected + 4):
                num = str(n)
                if at_end and text.endswith(num):
                    text = text[: -len(num)].rstrip()
                elif not at_end and re.match(rf"{num}(?!\d|\.\d)", text):
                    text = text[len(num):].lstrip()
                else:
                    continue
                expected, hits = n + 1, hits + 1
                break
            out.append(text)
        if hits > 30 and hits > 0.5 * filled:
            return out
    return lines


def clean_pdf_text(text: str) -> str:
    lines = [l for l in text.splitlines() if not _BANNER.search(l)]
    lines = [l for l in lines if not re.fullmatch(r"\s*\d{1,3}\s*", l)]  # page numbers
    return "\n".join(_strip_line_numbers(lines)).strip()


def pdf_to_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return clean_pdf_text("\n".join((page.extract_text() or "") for page in reader.pages))


# ── Sections ─────────────────────────────────────────────────────────────────

# A heading is a short line of its own, maybe numbered ("2 Methods", "C. Discussion", "## 4 Results").
_NUMBERING = r"[#\s]*(?:(?:\d+(?:\.\d+)*|[IVX]+|[A-Z])[.)]?\s+)?"
_HEADINGS = [(kind, re.compile(rf"({_NUMBERING})(?:{names})\s*[:.]?\s*", re.I)) for kind, names in [
    ("supplement", r"(?:supplementa(?:ry|l)|supporting|extended) (?:information|materials?|figures?|data|methods?|"
                   r"notes?|text|tables?|appendix)(?: \w+){0,2}|appendi(?:x|ces)"),
    ("drop", r"references?(?: and notes)?|bibliography|literature cited|works cited|acknowledge?ments?|"
             r"(?:author|authors'?|credit) contributions?.*|(?:competing|conflicts? of|declaration of).{0,30}|"
             r"funding|ethics.{0,20}"),
    ("availability", r"(?:data|code|materials?|software)(?:,? (?:and|&) \w+| and \w+ \w+)? availability.{0,12}|"
                     r"availability.{0,30}|resource availability"),
    ("methods", r"(?:(?:materials?|patients|subjects) (?:and|&) )?methods?(?: (?:and|&) materials?| details)?|"
                r"(?:online|star|experimental) ?(?:methods|procedures)|methodology"),
    ("discussion", r"(?:general )?discussion(?: (?:and|&) \w+)?|conclusions?|limitations.{0,20}"),
    ("main", r"abstract|introduction|background|results?(?: (?:and|&) discussion)?|experiments?|"
             r"figure legends?|main"),
]]
_FIRST_CAPTION = re.compile(r"\s*(?:Figure|Fig\.?) 1\s*[.:|]", re.I)
AVAILABILITY_WORDS = 250   # unheaded references often follow this section


def _heading(line: str) -> tuple[str, bool] | None:
    """(kind, numbered) when the line is a known section heading."""
    if len(line) > 70:
        return None
    for kind, rx in _HEADINGS:
        if m := rx.fullmatch(line):
            return kind, bool(m.group(1).strip(" #\t"))
    return None


def split_sections(text: str) -> list[tuple[str, str]]:
    """The text as (kind, text) blocks in reading order; kinds as in _HEADINGS."""
    blocks: list[tuple[str, list[str]]] = [("main", [])]
    for line in text.splitlines():
        h = _heading(line)
        if blocks[-1][0] == "drop" and _FIRST_CAPTION.match(line):
            h = ("main", False)   # figure captions often come after the references
        # A supplement has its own numbered "3. Results": still the supplement.
        if h and not (blocks[-1][0] == "supplement" and (h[1] or h[0] in ("main", "discussion"))):
            blocks.append((h[0], []))
        blocks[-1][1].append(line)
    out = []
    for kind, lines in blocks:
        body = "\n".join(lines).strip()
        if kind == "availability":
            body = _first_words(body, AVAILABILITY_WORDS)[0]
        if body and kind != "drop":
            out.append((kind, body))
    return out


CUT = "\n[…shortened here…]"


def _first_words(text: str, n: int) -> tuple[str, bool]:
    """(the first n words with the line breaks kept, whether something was cut)."""
    for i, m in enumerate(re.finditer(r"\S+", text)):
        if i == n:
            return text[: m.start()].rstrip(), True
    return text, False


def fit(text: str, max_words: int) -> tuple[str, bool]:
    """Keep the text within `max_words`: (text, shortened).

    References and acknowledgements always go. When the rest is too long, room is given in
    this order: availability, discussion, main text (minus a part kept for the methods),
    methods, supplement. A cut supplement alone does not count as shortened.
    """
    blocks = split_sections(text)
    size = lambda kind: sum(len(b.split()) for k, b in blocks if k == kind)
    left, budget = max_words, {}
    for kind in ("availability", "discussion", "main", "methods", "supplement"):
        room = left - min(size("methods"), max_words // 5) if kind == "main" else left
        budget[kind] = min(size(kind), max(room, 0))
        left -= budget[kind]
    out, shortened = [], False
    for kind, body in blocks:
        part, cut = _first_words(body, budget[kind])
        budget[kind] -= len(part.split())
        if cut:
            shortened |= kind != "supplement"
        if part:
            out.append(part + (CUT if cut else ""))
    return "\n\n".join(out), shortened


# ── Entry point ──────────────────────────────────────────────────────────────

MIN_WORDS = 800               # less than this is not a paper (error page, scanned PDF…)
RETRY_WAITS_S = (10, 30, 60)
# bioRxiv allows so many requests a minute per IP address, which GitHub's machines share with
# others. Its 429 answer says when the next minute starts ("Retry-After"): asking again right
# then works, any other moment is usually too late.
MAX_TOLD_WAITS = 10


def _from_html(url: str) -> str:
    return html_to_text(_download(url).text)


def _from_pdf(url: str) -> str:
    data = _download(url).content
    return pdf_to_text(data) if data.startswith(b"%PDF") else ""  # "" = a bot-check page


def _try(read, url: str, waits, why: list[str]) -> str | None:
    """The paper's text, retrying refused downloads; None when it can't be had. The reason of
    each failure is added to `why`."""
    attempt = told = 0
    while True:
        try:
            text = read(url)
            if len(text.split()) > MIN_WORDS:
                return text
            why.append("too short" if text else "not a PDF")
            if text:
                return None       # downloaded, but not a usable paper: no point in retrying
        except httpx.HTTPStatusError as e:
            why.append(f"HTTP {e.response.status_code}")
            if e.response.status_code == 404:
                return None
            after = e.response.headers.get("Retry-After", "")
            if e.response.status_code == 429 and after.isdigit() and told < MAX_TOLD_WAITS and waits:
                told += 1
                time.sleep(min(int(after), 120) + 1)
                continue
        except httpx.HTTPError as e:
            why.append(type(e).__name__)
        except Exception as e:    # noqa: BLE001 — pypdf raises many types on odd PDFs
            why.append(f"unreadable ({type(e).__name__})")
            return None
        if attempt >= len(waits):
            return None
        time.sleep(waits[attempt])
        attempt += 1


def get_fulltext(paper: Paper, max_words: int = 16000, waits=RETRY_WAITS_S, say=None) -> tuple[str, str]:
    """Return (text, method): 'html' or 'pdf', with ', shortened' when something other than the
    supplement was cut, or ('', 'abstract-only').

    arXiv: HTML rendering first, PDF as fallback. bioRxiv: PDF (on the first days its HTML page
    only has the abstract). `say` gets the reasons of the failures (no title: logs are public).
    """
    sources = []
    if paper.source == "arxiv":
        sources.append(("html", _from_html, f"https://arxiv.org/html/{paper.id}"))
    pdf_url = paper.pdf_url or (f"https://arxiv.org/pdf/{paper.id}" if paper.source == "arxiv" else None)
    if pdf_url:
        sources.append(("pdf", _from_pdf, pdf_url))
    result = "", "abstract-only"
    for method, read, url in sources:
        why: list[str] = []
        text = _try(read, url, waits, why)
        if why and say:
            say(f"[fulltext] {paper.source} {method}: {', '.join(why)}" + (" → then OK" if text else ""))
        if text:
            text, shortened = fit(text, max_words)
            result = text, method + (", shortened" if shortened else "")
            break
    return result


def coverage(method: str) -> str:
    """How much of the paper the script writer read, as shown in the app."""
    return "abstract" if method == "abstract-only" else "shortened" if "shortened" in method else "full"
