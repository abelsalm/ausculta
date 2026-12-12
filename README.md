# ausculta

*Latin: "listen!"*

**ausculta turns the newest arXiv papers in your research area into a personal podcast.**
Every day it reads what came out, picks the 1–3 papers that matter most *to you*, writes a
two-host conversation about them (in the style of NotebookLM audio overviews), and turns it
into a ~15-minute MP3 with a local text-to-speech model.

It is designed to be **almost free to run**: the filtering and the speech synthesis run locally
on your CPU, and the two LLM steps go through Claude Code in headless mode, using an existing
Claude subscription instead of a paid API.

---

## Status

| Part | Status |
|---|---|
| Fetch new papers from arXiv (daily RSS + API fallback for weekends) | ✅ working |
| Local embedding filter against your research profile | ✅ working |
| LLM rerank of the best candidates (Claude Haiku 5.5) | ✅ working |
| Full text of the picked papers (arXiv HTML, PDF fallback) | ✅ working |
| Two-host script (Claude Sonnet 5.5) | ✅ working |
| Local speech synthesis (Kokoro-82M, CPU) + MP3 with chapters | ✅ working |
| Automatic daily run (cron / GitHub Actions) | 🔜 next |
| Private podcast feed (RSS) on free storage → listen in any podcast app | 🔜 next |
| iOS app (SwiftUI): episode list, player, linked papers, 👍/👎 feedback | 📋 planned |
| Several podcasts (topics, sources, frequency each); bioRxiv, PubMed, journals | 📋 planned |
| Ranking that learns from your feedback | 📋 planned |

---

## How it works

```
 arXiv ──► fetch ──► filter ──► rerank ──► fulltext ──► script ──► tts ──► assemble ──► episode.mp3
         ~300–800    local       Claude      arXiv        Claude     Kokoro   ffmpeg      + chapters
          papers   embeddings    Haiku       HTML/PDF     Sonnet     (CPU)                + episode.json
                     → 30        → 1–3
```

1. **fetch** — today's arXiv announcements for your categories (RSS). arXiv does not announce
   on Friday/Saturday nights, so when the feed is empty it falls back to the arXiv API over the
   last few days.
2. **filter** — every title + abstract is embedded locally with SPECTER (a model trained on
   scientific papers) and compared with your *profile vector* (your key papers + your interests
   text). Keyword and author boosts are added. The top 30 go on. Free.
3. **rerank** — Claude Haiku 5.5 reads those 30 abstracts with your profile, scores them 0–10
   and picks the 1–3 best, with a sentence on *why it matters for you*. One small call.
4. **fulltext** — the full text of the picks, from arXiv's HTML rendering (clean sections, math
   kept as LaTeX), or the PDF if needed.
5. **script** — Claude Sonnet 5.5 writes a two-host conversation, **one call per paper**, then a
   short call for the intro and outro. Written for the ear: short sentences, no symbols, acronyms
   expanded, claims grounded in the paper. Target ≈ 15 minutes at a slow pace (≈ 2,100 words).
   If the model's safety classifier refuses a paper (see *Known issues*), that paper is retried
   with the fallback model, then with its abstract only, then skipped — the episode is still made.
6. **tts** — Kokoro-82M synthesises each turn with its host's voice, slowed down slightly.
   A pronunciation dictionary fixes jargon.
7. **assemble** — clips are joined with pauses, encoded as a mono MP3 with one chapter per paper.

### Cost

- Filter and speech: local, free.
- LLM calls: `claude -p` (Claude Code headless) with your Claude subscription — no API key and no
  per-token bill; calls count against your plan's usage limits. Each call is kept small: custom
  short system prompt, no tools, no saved session, structured JSON output.
  `ausculta usage` shows the tokens used (and what they would cost on the API, for reference).

---

## Setup

Requirements: Linux or macOS, [Claude Code](https://claude.com/claude-code) installed and signed in
(`claude` on your PATH), `ffmpeg`, `espeak-ng`, conda.

```bash
conda create -n ausculta python=3.12 -y
conda activate ausculta
pip install --index-url https://download.pytorch.org/whl/cpu torch   # CPU-only torch (smaller)
pip install -e ".[dev]"
```

The first run downloads the embedding model (~440 MB) and Kokoro (~330 MB).

Then **edit `config/profile.yaml`**: your interests, arXiv categories and 10–30 key papers.
This is what makes the podcast yours.

## Usage

```bash
ausculta run                      # today's episode, all stages
ausculta run --until rerank       # stop after a stage (fetch, filter, rerank, fulltext, script, tts, assemble)
ausculta run --mode api --lookback 4   # force the API over the last 4 days
ausculta redo script              # redo the script (and tts + assemble) for today
ausculta voice "Some text" --speed 0.85   # hear both voices, to tune voices/speed
ausculta usage                    # Claude token usage so far
pytest                            # tests
```

Every stage writes its result to `data/episodes/<date>/` and is **skipped if that result
exists**. So you can read `ranked.json` or `script.md`, delete what you want redone, and rerun.

| File | Content |
|---|---|
| `candidates.json` | all fetched papers |
| `filtered.json` | top 30 after the embedding filter, with scores |
| `ranked.json` | the picks with *why*, and the LLM score of all 30 |
| `fulltext/<id>.txt` | text given to the script writer |
| `script.json` / `script.md` | the script (structured / readable) |
| `clips/` | one WAV per spoken turn (TTS resumes from here if interrupted) |
| `episode.mp3` | the episode, with chapters |
| `chapters.json`, `episode.json` | chapter times; metadata and paper links (for the feed / app) |

---

## Repository structure

```
ausculta/
├── config/
│   ├── profile.yaml        Your research profile: interests, arXiv categories, key papers,
│   │                       keyword/author boosts. Drives filtering and reranking.
│   └── podcast.yaml        One podcast's settings: fetch mode, models and effort, episode length,
│                           host names and voices, speech speed and pauses, MP3 bitrate.
├── src/ausculta/
│   ├── cli.py              Command line (`ausculta run | redo | voice | usage`).
│   ├── pipeline.py         Runs the stages in order, saves every intermediate file, skips
│   │                       stages already done.
│   ├── config.py           Loads and validates the two YAML files.
│   ├── models.py           Shared data objects: Paper, Pick, Script (segments → turns).
│   ├── store.py            SQLite (data/ausculta.sqlite): papers seen, papers already featured
│   │                       (never repeated), episodes, cached embeddings.
│   ├── llm.py              Wrapper around `claude -p` (headless Claude Code): small prompt, no
│   │                       tools, JSON-schema output, retries, usage log in data/usage.jsonl.
│   ├── sources/
│   │   ├── arxiv.py        arXiv RSS + API (rate-limited to 1 request / 3 s), normalised to Paper.
│   │   └── fulltext.py     Full text from arXiv HTML (math kept as LaTeX), PDF fallback.
│   ├── rank/
│   │   ├── embed.py        Stage 1: local SPECTER embeddings vs. your profile vector, + boosts.
│   │   └── rerank.py       Stage 2: Claude Haiku scores 30 abstracts, picks 1–3 with a reason.
│   ├── script/
│   │   └── writer.py       One Sonnet call per paper segment + one for intro/outro; refusal
│   │                       fallback chain (fallback model → abstract only → skip).
│   ├── prompts/
│   │   ├── rerank.md       System prompt of the reranker.
│   │   └── script.md       System prompt of the script writer (hosts, structure, writing for
│   │                       the ear, accuracy rules, length).
│   ├── tts/
│   │   ├── kokoro_tts.py   Kokoro-82M on CPU: one WAV per turn, per-host voice, slowed speed.
│   │   └── lexicon.yaml    Pronunciation fixes (respellings or phonemes) for jargon.
│   └── audio/
│       └── assemble.py     Joins clips with pauses, encodes MP3 with chapters (ffmpeg).
├── tests/                  Unit tests (parsing, text extraction, LLM output and refusal
│                           handling, script fallback chain, audio assembly, prompts).
│                           No network or LLM calls.
├── data/                   (gitignored) database, caches, usage log, episodes.
├── CLAUDE.md               Notes for Claude Code when working on this repo.
└── pyproject.toml          Package definition and dependencies.
```

---

## Known issues

- **Safety-classifier false positives.** Claude Sonnet 5.5 has a biology safety classifier that
  sometimes refuses ordinary ML-for-biology papers (in testing: generative design of DNA/protein
  sequences and molecules). Refusals vary from run to run. The script stage handles it: a refused
  paper is retried with `script.refusal_fallback_model` (`claude-sonnet-5`), then with its
  abstract only, then skipped. Refused calls are marked `"refused": true` in `data/usage.jsonl`.
- **Embedding on CPU** takes ~2 min for ~300 new papers the first time; embeddings are cached
  in SQLite, so papers are never embedded twice.
- **Speech synthesis on CPU** runs at ~0.6× real time on an idle machine (a 16-minute episode ≈ 9–10
  minutes). The first full run took 88 minutes while the machine was busy and swapping — to
  investigate (thread count, memory pressure) before scheduling nightly runs.
- **Weekends:** the RSS feed is empty on Saturday/Sunday; the API fallback covers the last
  `fetch.lookback_days` days.

---

## Roadmap

1. **Daily automation** — cron on this machine, or GitHub Actions (headless Claude Code with a
   token from `claude setup-token`, Kokoro on the runner's CPU).
2. **Private podcast feed** — `feed.xml` + MP3s on free storage (Cloudflare R2 or GitHub Pages);
   subscribe in Apple Podcasts with "Follow a Show by URL".
3. **Quality** — claim-checking pass against the papers, richer pronunciation dictionary,
   intro/outro music.
4. **iOS app (SwiftUI)** — today's episode on top, history, background playback, chapters,
   paper cards (why picked, arXiv/PDF links), 👍/👎 per paper. Requires a Mac with Xcode.
5. **Multiple podcasts** — one config per podcast (topics, sources, frequency, length, voices);
   new source adapters (bioRxiv/medRxiv, PubMed, journal RSS, Semantic Scholar).
6. **Learning from feedback** — 👍/👎 update the profile and train a small reranker.
