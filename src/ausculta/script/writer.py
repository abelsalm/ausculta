"""Stage 6 — write the two-host script, in French, from the full text of the picked papers.

For each paper, in order:
  1. the writer (Sonnet) makes a teaching plan, then the conversation;
  2. a test listener (Haiku), who hears only the conversation, retells it and says where they
     got lost;
  3. the writer corrects the unclear turns, once.
Then one small call for the intro and outro.

The time spent on each paper follows its relevance (`share_minutes`). Notions explained in
earlier episodes are only recalled (`known`, from history.json).

Per-paper calls keep each request small, and isolate safety-classifier false
positives (possible on biology papers): a refused paper is retried with another model, then
with its abstract only, then skipped, and the rest of the episode is still produced.
"""

from __future__ import annotations

import json
import logging

from ..config import Profile, ScriptCfg
from ..episodes import parse
from ..llm import LLMError, RefusalError, call, load_prompt
from ..models import Anchor, Paper, Pick, Script, Segment, Turn

log = logging.getLogger(__name__)

MIN_FRACTION = 0.4   # a part shorter than this fraction of its target is rejected
MAX_CONCEPTS = 3


def _object(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _turns_schema(host_names: list[str]) -> dict:
    return {"type": "array", "items": _object({
        "speaker": {"type": "string", "enum": host_names},
        "text": {"type": "string"}, "tone": {"type": "string"}})}


def segment_schema(host_names: list[str]) -> dict:
    text = {"type": "string"}
    return _object({
        "plan": _object({"context": text, "idea": text,
                         "steps": {"type": "array", "items": text},
                         "concepts": {"type": "array", "maxItems": MAX_CONCEPTS,
                                      "items": _object({"name": text, "explanation": text})},
                         "example": text, "doubt": text}),
        "title": text, "turns": _turns_schema(host_names),
        "anchor_key": {"type": ["string", "null"]}})


def wrap_schema(host_names: list[str]) -> dict:
    return _object({"episode_title": {"type": "string"}, "summary": {"type": "string"},
                    "intro": _turns_schema(host_names), "outro": _turns_schema(host_names)})


LISTENER_SCHEMA = _object({
    "retold": {"type": "string"},
    "unclear": {"type": "array", "items": _object({"turn": {"type": "integer"},
                                                   "problem": {"type": "string"}})}})


def revise_schema(host_names: list[str]) -> dict:
    return _object({"changes": {"type": "array", "items": _object({
        "first": {"type": "integer"}, "last": {"type": "integer"},
        "turns": _turns_schema(host_names)})}})


# ── Time per paper ───────────────────────────────────────────────────────────

def share_minutes(scores: list[float], has_text: list[bool], cfg: ScriptCfg) -> list[float]:
    """Minutes for each paper: equal when equally relevant, more for the most relevant.

    The share grows with (score − 3): 9/9/9 → 6/6/6 min and 9/7/5 → 9/6/3 min for 18 min. Each
    paper stays between `min_paper_minutes` and `max_paper_minutes` (`max_abstract_minutes` when
    only its abstract was read), even if the episode is then a little shorter.
    """
    low = cfg.min_paper_minutes
    high = [cfg.max_paper_minutes if t else cfg.max_abstract_minutes for t in has_text]
    if len(scores) == 1 and has_text[0]:
        high = [cfg.target_minutes]
    weight = [max(s - 3, 0.5) for s in scores]
    room = cfg.target_minutes - cfg.intro_outro_minutes
    # minutes = weight × rate, kept between the limits; look for the rate that fills the episode.
    share = lambda rate: [min(max(w * rate, low), h) for w, h in zip(weight, high)]
    lo, hi = 0.0, 2 * max(high) / min(weight)
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if sum(share(mid)) < room else (lo, mid)
    return share(hi)


# ── Prompts ──────────────────────────────────────────────────────────────────

def roles(cfg: ScriptCfg, index: int) -> list[str]:
    """Who explains, who doubts, and (with three hosts) who asks the simple questions, for paper
    `index` (1-based): the hosts take turns."""
    names = [h.name for h in cfg.hosts]
    k = (index - 1) % len(names)
    return names[k:] + names[:k]


def _hosts_lines(cfg: ScriptCfg) -> list[str]:
    return ["# The hosts", *(f"- {h.name}: {h.role}" for h in cfg.hosts)]


def anchor_lines(anchors: list[Anchor]) -> list[str]:
    """Prompt section proposing library papers as anchors (the model keeps 0 or 1)."""
    if not anchors:
        return ["", "# The listener's library", "No related paper found: set `anchor_key` to null."]
    lines = ["", "# Candidate anchors from the listener's Zotero library"]
    same = [a for a in anchors if a.same_paper]
    if same:
        lines.append("This exact paper is already in the listener's library: say so briefly.")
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
            "in one or two turns (« ça rejoint le papier de <first author> que tu as dans ta "
            "bibliothèque »), saying concretely what links or contrasts the two, and set "
            "`anchor_key` to its key. If the links are superficial, mention none and set "
            "`anchor_key` to null.")
    else:
        lines.append("Set `anchor_key` to null.")
    return lines


def segment_prompt(profile: Profile, paper: Paper, pick: Pick, text: str, method: str,
                   index: int, total: int, previous: Segment | None, words: int,
                   cfg: ScriptCfg, anchors: list[Anchor] | None = None,
                   known: list[str] | None = None) -> str:
    explains, doubts, *asks = roles(cfg, index)
    lines = [
        "# Task",
        f"Write the segment about the paper below. This is paper {index} of {total}.",
        f"{explains} EXPLAINS this paper; {doubts} is the SCEPTIC."
        + "".join(f" {name} is the CANDID one." for name in asks),
        f"Length: about {words} words.",
        "`title`: a short spoken-style chapter title, in French.",
        "",
        *_hosts_lines(cfg),
        "",
    ]
    if previous:
        lines += [f"# End of the previous segment (\"{previous.title}\"), to continue from",
                  *(f"{t.speaker}: {t.text}" for t in previous.turns[-3:]), ""]
    else:
        lines += ["This segment comes right after the intro, which has greeted the listener.", ""]
    lines += [
        "# Notions already explained to the listener in earlier episodes",
        "; ".join(known) if known else "None yet.",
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
    words = int(cfg.intro_outro_minutes * cfg.words_per_minute)
    lines = [
        "# Task",
        "Write the intro and the outro of the episode whose paper segments are below.",
        f"{cfg.hosts[0].name} opens the episode.",
        f"Episode date: {spoken_date(episode_date)}.",
        f"Intro (about {words * 3 // 5} words): a quick hello with the hosts' names, then the day's "
        "papers: for each one, the general question it belongs to and what it brings, in one or two "
        "plain sentences. No teaser, no suspense; a link between the papers only if it is real.",
        f"Outro (about {words * 2 // 5} words): for each paper, what it changes in the bigger picture "
        "of its field, in the hosts' own words, then a short goodbye.",
        "`episode_title`: a short title in French. `summary`: 2–3 sentences of show notes in French.",
        "",
        *_hosts_lines(cfg),
        "",
        "# The listener",
        profile.interests.strip(),
        "",
        "# Paper segments, in order",
    ]
    for i, seg in enumerate(segments, 1):
        lines.append(f"\n## Segment {i}: {seg.title}")
        lines += [f"{t.speaker}: {t.text}" for t in seg.turns]
    if skipped:
        lines += ["", "(Do not mention papers other than those above.)"]
    return "\n".join(lines)


def _words(turns: list[Turn]) -> int:
    return sum(len(t.text.split()) for t in turns)


def _numbered(turns: list[Turn]) -> list[str]:
    return [f"[{i}] {t.speaker}: {t.text}" + (f"  (tone: {t.tone})" if t.tone else "")
            for i, t in enumerate(turns, 1)]


# ── Test listener and corrections ────────────────────────────────────────────

def apply_changes(turns: list[Turn], changes: list[dict]) -> list[Turn]:
    """Replace the turns first…last (1-based) of each change; invalid or overlapping ones are left out."""
    out, limit = list(turns), len(turns) + 1
    for c in sorted(changes, key=lambda c: c["first"], reverse=True):
        first, last = c["first"], c["last"]
        if 1 <= first <= last < limit and c["turns"]:
            out[first - 1: last] = [Turn(**t) for t in c["turns"]]
            limit = first
    return out


def check_clarity(seg: Segment, plan: dict, paper: Paper, cfg: ScriptCfg, say=print) -> Segment:
    """One round of test listening and corrections. The segment is kept as it is on any failure."""
    try:
        heard = call("\n".join(_numbered(seg.turns)), model=cfg.listener_model, effort="low",
                     schema=LISTENER_SCHEMA, system_prompt=load_prompt("listener"),
                     label=f"listen:{paper.id}").data
        prompt = "\n".join([
            "# Plan", json.dumps(plan, ensure_ascii=False, indent=1),
            "", "# Abstract of the paper", paper.abstract,
            "", "# Turns", *_numbered(seg.turns),
            "", "# The listener's report", f"Retold: {heard['retold']}", "Unclear:",
            *([f"- turn {u['turn']}: {u['problem']}" for u in heard["unclear"][:5]] or ["- nothing"])])
        changes = call(prompt, model=cfg.model, effort=cfg.wrap_effort,
                       fallback_model=cfg.fallback_model, schema=revise_schema([h.name for h in cfg.hosts]),
                       system_prompt=load_prompt("revise"), label=f"revise:{paper.id}").data["changes"]
        turns = apply_changes(seg.turns, changes)
        if not 0.8 <= _words(turns) / _words(seg.turns) <= 1.3:
            say("[script] corrections changed the length too much; not used")
            return seg
        say(f"[script] test listener: {len(heard['unclear'])} unclear place(s), {len(changes)} correction(s)")
        return seg.model_copy(update={"turns": turns})
    except (LLMError, KeyError) as e:
        say(f"[script] WARNING: clarity check skipped ({type(e).__name__})")
        return seg


# ── Writing ──────────────────────────────────────────────────────────────────

class TooShortError(LLMError):
    """The segment is much shorter than asked. It is kept, in case no other attempt does better."""

    def __init__(self, seg: Segment, plan: dict):
        super().__init__(f"segment for {seg.paper_id} too short ({_words(seg.turns)} words)")
        self.seg, self.plan = seg, plan


def _write_segment(profile, paper, pick, text, method, i, n, prev, words, cfg,
                   model: str | None = None, tag: str = "",
                   anchors: list[Anchor] | None = None,
                   known: list[str] | None = None) -> tuple[Segment, dict]:
    hosts = [h.name for h in cfg.hosts]
    model = model or cfg.model
    res = call(segment_prompt(profile, paper, pick, text, method, i, n, prev, words, cfg, anchors, known),
               model=model, effort=cfg.effort,
               fallback_model=cfg.fallback_model if model == cfg.model else None,
               schema=segment_schema(hosts), system_prompt=load_prompt("script"),
               label=f"script:{paper.id}{tag}")
    plan = res.data["plan"]
    valid = {a.zotero_key for a in anchors or [] if not a.same_paper}
    key = res.data.get("anchor_key")
    already = {k.lower() for k in known or []}
    seg = Segment(title=res.data["title"], paper_id=paper.id,
                  turns=[Turn(**t) for t in res.data["turns"]],
                  anchor_key=key if key in valid else None,
                  abstract_only=not text,
                  concepts=[c["name"] for c in plan["concepts"][:MAX_CONCEPTS]
                            if c["name"].lower() not in already])
    if _words(seg.turns) < MIN_FRACTION * words:
        raise TooShortError(seg, plan)
    return seg, plan


def write_script(profile: Profile, papers: list[tuple[Paper, Pick, str, str, list[Anchor]]],
                 cfg: ScriptCfg, episode_date: str, say=print,
                 known: list[str] | None = None) -> tuple[Script, list[Pick]]:
    """Return (script, skipped_picks)."""
    n = len(papers)
    minutes = share_minutes([p[1].relevance for p in papers], [bool(p[2]) for p in papers], cfg)
    say("[script] minutes per paper: " + " / ".join(f"{m:.1f}" for m in minutes))
    short = int(cfg.min_paper_minutes * cfg.words_per_minute)
    known = list(known or [])
    segments: list[Segment] = []
    skipped: list[Pick] = []
    for i, (paper, pick, text, method, anchors) in enumerate(papers, 1):
        prev = segments[-1] if segments else None
        k = len(segments) + 1
        words = int(minutes[i - 1] * cfg.words_per_minute)
        # Attempts, in order: full text with the main model; full text with the
        # refusal-fallback model; abstract only with the main model; then skip (or keep the
        # longest of the segments that were too short).
        attempts = [(text, method, words, None, "")]
        if cfg.refusal_fallback_model:
            attempts.append((text, method, words, cfg.refusal_fallback_model, ":fallback"))
        if text:
            attempts.append(("", "abstract-only", short, None, ":abstract"))
        seg, shorts = None, []
        for a_text, a_method, a_words, a_model, tag in attempts:
            try:
                seg, plan = _write_segment(profile, paper, pick, a_text, a_method, k, n, prev, a_words,
                                           cfg, model=a_model, tag=tag, anchors=anchors, known=known)
                if tag:
                    say(f"[script] paper {i}/{n}: succeeded with attempt '{tag[1:]}'")
                break
            except RefusalError:
                say(f"[script] paper {i}/{n}: refused by the safety classifier"
                    + (f" (attempt '{tag[1:]}')" if tag else ""))
            except TooShortError as e:
                say(f"[script] paper {i}/{n}: too short ({_words(e.seg.turns)} words for {a_words})")
                if e.seg.turns:
                    shorts.append(e)
        if seg is None and shorts:
            best = max(shorts, key=lambda e: _words(e.seg.turns))
            seg, plan = best.seg, best.plan
        if seg is None:
            say(f"[script] paper {i}/{n}: every attempt refused; skipping this paper")
            skipped.append(pick)
            continue
        seg = check_clarity(seg, plan, paper, cfg, say)
        known = seg.concepts + known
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
                  Segment(title="Conclusion", turns=[Turn(**t) for t in d["outro"]])],
    )
    words = script.word_count()
    if not 0.75 * cfg.target_words <= words <= 1.3 * cfg.target_words:
        log.warning("Script length %d words is far from the target %d.", words, cfg.target_words)
    return script, skipped
