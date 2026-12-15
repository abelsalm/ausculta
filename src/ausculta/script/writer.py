"""Stage 3 — write the two-host script from the full text of the picked papers.

One call per paper (Sonnet), then one small call for the intro and outro.
Per-paper calls keep each request small, and isolate safety-classifier false
positives (possible on biology papers): a refused paper is retried with its
abstract only, then skipped, and the rest of the episode is still produced.
"""

from __future__ import annotations

import logging

from ..config import Profile, ScriptCfg
from ..episodes import parse
from ..llm import LLMError, RefusalError, call, load_prompt
from ..models import Anchor, Paper, Pick, Script, Segment, Turn

log = logging.getLogger(__name__)

INTRO_OUTRO_WORDS = 250
MIN_FRACTION = 0.4   # a part shorter than this fraction of its target is rejected


def _turns_schema(host_names: list[str]) -> dict:
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "speaker": {"type": "string", "enum": host_names},
                "text": {"type": "string"},
                "pace": {"type": "string", "enum": ["slow", "normal", "lively"]},
            },
            "required": ["speaker", "text", "pace"],
            "additionalProperties": False,
        },
    }


def segment_schema(host_names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {"title": {"type": "string"}, "turns": _turns_schema(host_names),
                       "anchor_key": {"type": ["string", "null"]}},
        "required": ["title", "turns", "anchor_key"],
        "additionalProperties": False,
    }


def wrap_schema(host_names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "episode_title": {"type": "string"},
            "summary": {"type": "string"},
            "intro": _turns_schema(host_names),
            "outro": _turns_schema(host_names),
        },
        "required": ["episode_title", "summary", "intro", "outro"],
        "additionalProperties": False,
    }


def _hosts_line(cfg: ScriptCfg) -> str:
    return f"Lead host: {cfg.hosts[0].name}. Second host: {cfg.hosts[1].name}."


def roles(cfg: ScriptCfg, index: int) -> tuple[str, str]:
    """(expert, questioner) for paper `index` (1-based): the hosts alternate."""
    a, b = cfg.hosts[0].name, cfg.hosts[1].name
    return (a, b) if index % 2 == 1 else (b, a)


def _roles_line(cfg: ScriptCfg, index: int) -> str:
    expert, asker = roles(cfg, index)
    return (f"Roles for this paper: {expert} is the EXPERT and {asker} is the QUESTIONER "
            f"(see the style guide). {asker} opens with the transition and hands over to {expert}.")


def anchor_lines(anchors: list[Anchor]) -> list[str]:
    """Prompt section proposing library papers as anchors (the model keeps 0 or 1)."""
    if not anchors:
        return ["", "# The listener's library", "No related paper found: set `anchor_key` to null."]
    lines = ["", "# Candidate anchors from the listener's Zotero library"]
    same = [a for a in anchors if a.same_paper]
    if same:
        lines.append("This exact paper is already in the listener's library: say so briefly "
                     "(\"you already have this one in your library\").")
    others = [a for a in anchors if not a.same_paper]
    if others:
        lines.append("Papers from the listener's library that may relate to this one:")
        for a in others:
            who = " ".join(x for x in (a.first_author, a.year) if x)
            lines.append(f"- key {a.zotero_key}: \"{a.title}\"" + (f" ({who})" if who else "")
                         + (f" — {a.abstract[:600]}" if a.abstract else ""))
        lines.append(
            "If, and only if, one of them is genuinely connected (same question, same method, "
            "a result that confirms or contradicts it), pick the best one: have a host mention it "
            "in one or two turns as an anchor (\"this connects to the <first author> paper in your "
            "library on …\"), saying concretely what links or contrasts the two, and set "
            "`anchor_key` to its key. If the links are superficial, mention none and set "
            "`anchor_key` to null.")
    else:
        lines.append("Set `anchor_key` to null.")
    return lines


def segment_prompt(profile: Profile, paper: Paper, pick: Pick, text: str, method: str,
                   index: int, total: int, previous_title: str | None, words: int,
                   cfg: ScriptCfg, anchors: list[Anchor] | None = None) -> str:
    position = (f"This is paper {index} of {total}." +
                (f" The previous segment was about: \"{previous_title}\"." if previous_title
                 else " It comes right after the intro."))
    lines = [
        "# Task",
        f"Write the segment about the paper below. {position}",
        _roles_line(cfg, index),
        f"Length: about {words} words.",
        "`title`: a short spoken-style chapter title for this paper.",
        "",
        "# The listener",
        profile.interests.strip(),
        "",
        "# Paper",
        f"Title: {paper.title}",
        f"Authors: {', '.join(paper.authors[:8])}{' et al.' if len(paper.authors) > 8 else ''}",
        f"Why it was picked for the listener: {pick.why}",
        f"Abstract: {paper.abstract}",
    ]
    lines += anchor_lines(anchors or [])
    lines += ([f"Full text ({method}):", text] if text
              else ["Full text: not available (abstract only)."])
    return "\n".join(lines)


def spoken_date(episode: str) -> str:
    """'2026-12-14-2' → '2026-12-14 (episode 2 of that day: …)'."""
    try:
        day, number = parse(episode)
    except ValueError:
        return episode
    return day if number == 1 else (f"{day} (episode {number} of that day, with other papers: "
                                    "the greeting can mention it in a few words)")


def wrap_prompt(profile: Profile, segments: list[Segment], episode_date: str,
                cfg: ScriptCfg, skipped: list[Pick]) -> str:
    lines = [
        "# Task",
        "Write the intro and the outro of the episode whose paper segments are below.",
        _hosts_line(cfg),
        f"Episode date: {spoken_date(episode_date)}.",
        f"Intro: greet, name today's papers in one line each (about {INTRO_OUTRO_WORDS * 3 // 5} words).",
        f"Outro: one-sentence takeaway per paper, then sign off (about {INTRO_OUTRO_WORDS * 2 // 5} words).",
        "`episode_title`: a short title for the episode. `summary`: 2–3 sentences of show notes.",
        "",
        "# The listener",
        profile.interests.strip(),
        "",
        "# Paper segments, in order",
    ]
    for i, seg in enumerate(segments, 1):
        lines.append(f"\n## Segment {i}: {seg.title}")
        lines += [f"{t.speaker}: {t.plain}" for t in seg.turns]
    if skipped:
        lines += ["", "(Do not mention papers other than those above.)"]
    return "\n".join(lines)


def _words(turns: list[Turn]) -> int:
    return sum(len(t.plain.split()) for t in turns)


def _write_segment(profile, paper, pick, text, method, i, n, prev, words, cfg,
                   model: str | None = None, tag: str = "",
                   anchors: list[Anchor] | None = None) -> Segment:
    hosts = [h.name for h in cfg.hosts]
    model = model or cfg.model
    res = call(segment_prompt(profile, paper, pick, text, method, i, n, prev, words, cfg, anchors),
               model=model, effort=cfg.effort,
               fallback_model=cfg.fallback_model if model == cfg.model else None,
               schema=segment_schema(hosts), system_prompt=load_prompt("script"),
               label=f"script:{paper.id}{tag}")
    valid = {a.zotero_key for a in anchors or [] if not a.same_paper}
    key = res.data.get("anchor_key")
    seg = Segment(title=res.data["title"], paper_id=paper.id,
                  turns=[Turn(**t) for t in res.data["turns"]],
                  anchor_key=key if key in valid else None,
                  abstract_only=not text)
    target = words if text else words // 2
    if _words(seg.turns) < MIN_FRACTION * target:
        raise LLMError(f"segment for {paper.id} too short ({_words(seg.turns)} words)")
    return seg


def write_script(profile: Profile, papers: list[tuple[Paper, Pick, str, str, list[Anchor]]],
                 cfg: ScriptCfg, episode_date: str, say=print) -> tuple[Script, list[Pick]]:
    """Return (script, skipped_picks)."""
    n = len(papers)
    per_paper = max(300, (cfg.target_words - INTRO_OUTRO_WORDS) // n)
    segments: list[Segment] = []
    skipped: list[Pick] = []
    for i, (paper, pick, text, method, anchors) in enumerate(papers, 1):
        prev = segments[-1].title if segments else None
        k = len(segments) + 1
        # Attempts, in order: full text with the main model; full text with the
        # refusal-fallback model; abstract only with the main model; then skip.
        attempts = [(text, method, per_paper, None, "")]
        if cfg.refusal_fallback_model:
            attempts.append((text, method, per_paper, cfg.refusal_fallback_model, ":fallback"))
        if text:
            attempts.append(("", "abstract-only", per_paper // 2, None, ":abstract"))
        seg = None
        for a_text, a_method, a_words, a_model, tag in attempts:
            try:
                seg = _write_segment(profile, paper, pick, a_text, a_method, k, n, prev,
                                     a_words, cfg, model=a_model, tag=tag, anchors=anchors)
                if tag:
                    say(f"[script] paper {i}/{n}: succeeded with attempt '{tag[1:]}'")
                break
            except RefusalError:
                say(f"[script] paper {i}/{n}: refused by the safety classifier"
                    + (f" (attempt '{tag[1:]}')" if tag else ""))
        if seg is None:
            say(f"[script] paper {i}/{n}: every attempt refused; skipping this paper")
            skipped.append(pick)
            continue
        segments.append(seg)
        say(f"[script] segment {i}/{n}: {_words(seg.turns)} words")
    if not segments:
        raise LLMError("every paper was refused; no script")

    hosts = [h.name for h in cfg.hosts]
    res = call(wrap_prompt(profile, segments, episode_date, cfg, skipped),
               model=cfg.model, effort=cfg.wrap_effort, fallback_model=cfg.fallback_model,
               schema=wrap_schema(hosts), system_prompt=load_prompt("script"), label="script:wrap")
    d = res.data
    script = Script(
        episode_title=d["episode_title"],
        summary=d["summary"],
        segments=[Segment(title="Intro", turns=[Turn(**t) for t in d["intro"]]),
                  *segments,
                  Segment(title="Outro", turns=[Turn(**t) for t in d["outro"]])],
    )
    words = script.word_count()
    if not 0.75 * cfg.target_words <= words <= 1.3 * cfg.target_words:
        log.warning("Script length %d words is far from the target %d.", words, cfg.target_words)
    return script, skipped
