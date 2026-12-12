"""Light speech markup that the script writer may use inside a turn.

    *word*                    emphasis: the word gets a strong (primary) stress
    {Tkačik|/tkˈɑʧɪk/}        a hard word with its pronunciation, in Kokoro's phoneme
                              alphabet; ˈ marks the stressed syllable

Both are turned into misaki's link syntax before synthesis (`[word](+2)` and
`[word](/phonemes/)`). A pronunciation that uses symbols Kokoro does not know is
dropped and the word is read normally. For display (script.md, prompts) the markup
is removed or kept as Markdown italics.
"""

from __future__ import annotations

import re

# Kokoro's US-English phoneme symbols (misaki): stress marks, consonants, vowels and
# diphthongs (A = "ay" in day, I = "eye", O = "oh", W = "ow" in now, Y = "oy").
PHONEMES = set("ˈˌ" "bdfhjklmnpstvwzɡŋɹʃʒðθʤʧɾʔT" "AIOWYiuæɑɔəɛɜɪʊʌɚᵻᵊː" " -")

EMPH_RE = re.compile(r"\*([^\s*][^*]*?)\*")
HARD_RE = re.compile(r"\{([^{}|]+)\|\s*/([^/{}]+)/\s*\}")
LINK_RE = re.compile(r"\[[^\]]+\]\([^)]*\)")  # misaki link (from the lexicon or markup)


def valid_phonemes(ps: str) -> bool:
    return bool(ps.strip()) and all(c in PHONEMES for c in ps) and any(c in "ˈˌ" for c in ps)


def plain(text: str) -> str:
    """Text without any markup (word counts, prompts)."""
    return EMPH_RE.sub(r"\1", HARD_RE.sub(r"\1", text))


def display(text: str) -> str:
    """Readable form: emphasis kept as Markdown italics, pronunciations dropped."""
    return HARD_RE.sub(r"\1", text)


def _apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    for word in sorted(lexicon, key=len, reverse=True):  # "GNNs" before "GNN"
        text = re.sub(rf"(?<![\w-]){re.escape(word)}(?![\w-])", lexicon[word], text)
    return text


def to_tts(text: str, lexicon: dict[str, str] | None = None) -> str:
    """Script text → Kokoro input (misaki links), with lexicon fixes outside the markup."""
    def hard(m: re.Match) -> str:
        word, ps = m.group(1).strip(), m.group(2).strip()
        return f"[{word}](/{ps}/)" if valid_phonemes(ps) else word

    def emph(m: re.Match) -> str:
        # misaki links hold one token: stress each word of a multi-word emphasis.
        out = []
        for w in m.group(1).split():
            core = re.match(r"^(\W*)(.*?)(\W*)$", w)
            if LINK_RE.fullmatch(w) or not core.group(2):
                out.append(w)
            else:  # punctuation stays outside the link: "*really,*" → "[really](+2),"
                out.append(f"{core.group(1)}[{core.group(2)}](+2){core.group(3)}")
        return " ".join(out)

    text = HARD_RE.sub(hard, text)
    if lexicon:  # keep links intact, fix the rest
        parts = re.split(f"({LINK_RE.pattern})", text)
        text = "".join(p if LINK_RE.fullmatch(p) else _apply_lexicon(p, lexicon) for p in parts)
    text = EMPH_RE.sub(emph, text)
    return text.replace("*", "")
