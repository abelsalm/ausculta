# ausculta

*Latin: "listen!"*

**ausculta turns the newest arXiv and bioRxiv papers in your research area into a personal podcast.**
Every day it reads what came out, picks the 1–3 papers that matter most *to you*, links each one
to the closest paper of your own Zotero library, writes a two-host conversation about them (in
the style of NotebookLM audio overviews), and turns it into a ~15-minute MP3 with a local
text-to-speech model.

It is designed to be **almost free to run**: the filtering and the speech synthesis run locally
on your CPU, and the two LLM steps go through Claude Code in headless mode, using an existing
Claude subscription instead of a paid API.

---

## Status

| Part | Status |
|---|---|
| Fetch new papers from arXiv (daily RSS + API fallback for weekends) | ✅ working |
| Fetch new preprints from bioRxiv (chosen subject areas) | ✅ working |
| Local embedding filter against your research profile | ✅ working |
| LLM rerank of the best candidates (Claude Haiku 5.5) | ✅ working |
| Full text of the picked papers (arXiv HTML, PDF fallback; bioRxiv PDF) | ✅ working |
| Zotero anchors: link each pick to the closest paper of your library | ✅ working |
| Two-host script (Claude Sonnet 5.5) | ✅ working |
| Local speech synthesis (Kokoro-82M, CPU) + MP3 with chapters | ✅ working |
| Automatic daily run (GitHub Actions) + phone notification (ntfy) | ✅ working |
| Podcast RSS feed (listen in any podcast app) | 📋 planned |
| iOS app (SwiftUI): today's episode, history, player with chapters, paper cards, top 10, transcript | 🚧 runs on sample data |
| Publish episodes + `feed.json` to GitHub Releases (read by the app) | ✅ working |
| 👍/👎 feedback in the app | 📋 later |
| Several podcasts (topics, sources, frequency each); PubMed, journals | 📋 planned |
| Ranking that learns from your feedback | 📋 planned |

---

## How it works

```
 arXiv  ─┐                                                   Zotero
 bioRxiv ┴► fetch ──► filter ──► rerank ──► fulltext ──► anchor ──► script ──► tts ──► assemble ──► episode.mp3
          ~400–900    local       Claude      HTML/PDF    local       Claude     Kokoro   ffmpeg      + chapters
           papers   embeddings    Haiku                  embeddings  Sonnet     (CPU)                + episode.json
                      → 30        → 1–3                  → ≤3 cand.  keeps ≤1
```

1. **fetch** — today's arXiv announcements for your categories (RSS); arXiv does not announce
   on Friday/Saturday nights, so when the feed is empty it falls back to the arXiv API over the
   last few days. Plus bioRxiv's new preprints (first versions only) of your subject areas over
   the last 2 days, from api.biorxiv.org.
2. **filter** — every title + abstract is embedded locally with SPECTER (a model trained on
   scientific papers) and compared with your *profile vector* (your key papers + your interests
   text). Keyword and author boosts are added. The top 30 go on. Free.
3. **rerank** — Claude Haiku 5.5 reads those 30 abstracts with your profile, scores them 0–10
   and picks the 1–3 best, with a sentence on *why it matters for you*. In the same call it writes
   `top10.md`: the 10 best-scored papers (picks first), each with a two-sentence summary and one
   sentence on why it was chosen, or why it came close but was not. One small call.
4. **fulltext** — the full text of the picks: arXiv's HTML rendering (clean sections, math kept
   as LaTeX) or its PDF; bioRxiv's PDF (its HTML/XML are behind a bot check).
5. **anchor** — your Zotero library (via Zotero's local API; a read-only copy of its database if
   Zotero is closed; else the last snapshot) is embedded with the same model, and up to 3 library
   papers close to each pick are proposed. Embedding similarity alone can't tell a real link from
   a coincidence (see *Known issues*), so the script writer, who reads the full paper, keeps at most
   one genuine link — a host then says e.g. *"this connects to the Bryan paper in your library…"* —
   or none. The chosen anchor is saved in `episode.json`.
6. **script** — Claude Sonnet 5.5 writes a two-host conversation, **one call per paper**, then a
   short call for the intro and outro. For each paper one host is the expert (explains, gives an
   opinion) and the other the questioner (asks, rephrases, pushes back); they swap from one paper
   to the next. Written for the ear: short sentences, no symbols, acronyms expanded, claims
   grounded in the paper. Target ≈ 17.5 minutes (≈ 2,350 words), so the episode lands between
   15 and 20 minutes (a warning is printed otherwise).
   If the model's safety classifier refuses a paper (see *Known issues*), that paper is retried
   with the fallback model, then with its abstract only, then skipped — the episode is still made.
7. **tts** — Kokoro-82M synthesises each turn with its host's voice, slowed down slightly
   (Maya: American `af_heart`; Leo: British `bm_george`, read with Kokoro's British English
   pronunciation: each host can have its own `lang_code`).
   Each episode, a host's voice gets 15–35 % of a second voice of the same kind mixed in
   (random choice, varying a little from turn to turn), so it never sounds exactly the same.
   Each turn's speed varies a little with the `pace` the writer chose (slow / normal / lively)
   plus a ±2 % jitter. A pronunciation dictionary fixes jargon, and the writer's speech markup is
   applied: `{Tkačik|/tkˈɑʧɪk/}` gives a hard word its pronunciation with the stressed syllable
   (ˈ), `*is*` stresses a small word (Kokoro only changes words that are normally unstressed).
8. **assemble** — clips are joined with pauses that depend on context (shorter after a question
   or a short reaction, longer between papers, all with a small random jitter); a short reaction
   ("Mm-hm.") starts slightly before the other host finishes, and inside long turns the listening
   host now and then says "mm-hm", "yeah"… quietly, in a natural pause. Hosts are panned slightly
   left and right; a light generated background plays underneath (room tone, smooth "focus"
   noise, and a fire with hiss, crackles of varying density, pops and the odd settling log); ffmpeg adds gentle
   compression, a faint shared reverb and loudness normalisation (−16 LUFS), and encodes a stereo
   MP3 with one chapter per paper.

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

Then **edit `config/profile.yaml`**: your interests, arXiv categories, bioRxiv subject areas and
10–30 key papers (arXiv ids or DOIs; abstracts come from your Zotero library, else bioRxiv or
Semantic Scholar). This is what makes the podcast yours.

Optional, for Zotero anchors: in Zotero, *Settings → Advanced → "Allow other applications on this
computer to communicate with Zotero"*, and set `zotero.sqlite_path` in `config/podcast.yaml` (used
when Zotero is closed). Set `zotero.enabled: false` to turn anchors off.

## Usage

```bash
ausculta run                      # today's episode, all stages
ausculta run --until rerank       # stop after a stage (fetch, filter, rerank, fulltext, anchor, script, tts, assemble)
ausculta run --quiet              # hide paper titles and Zotero matches (public CI logs)
ausculta run --mode api --lookback 4   # force the API over the last 4 days
ausculta redo script              # redo the script (and tts + assemble) for today
ausculta voice "Some text" --speed 0.85   # hear both voices, to tune voices/speed
ausculta publish --base-url URL --feed feed.json   # app files of an episode + add it to feed.json (used by CI)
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
| `top10.md` | the day's 10 best papers: 2-sentence summary + why chosen / why not, with links |
| `fulltext/<id>.txt` | text given to the script writer (bioRxiv DOIs: `/` → `_`) |
| `anchors.json` | candidate Zotero papers for each pick, with similarities |
| `script.json` / `script.md` | the script (structured / readable) |
| `clips/` | one WAV per spoken turn (TTS resumes from here if interrupted) |
| `episode.mp3` | the episode (stereo, with chapters) |
| `chapters.json`, `episode.json` | chapter times; metadata, paper links and the Zotero anchor used (for the feed / app) |
| `publish/entry.json`, `publish/transcript.json` | the episode as listed in the app's feed.json; the transcript without speech markup |

---

## Automation (GitHub Actions)

`.github/workflows/daily.yml` makes the episode every morning on GitHub's free Linux runner
(about 04:30 UTC), uploads it as a workflow artifact and **publishes it for the iOS app**: a
GitHub Release `episode-<podcast id>-<date>` with the MP3, `transcript.json` and `entry.json`,
and `feed.json` (all episodes) on the rolling `feed` release, which the app downloads. The phone
notification opens the episode's release. The workflow needs `contents: write` for this (set in
the file); the releases are public, like the repo — including the Zotero titles the hosts link to. It can also be started by hand:
repo → **Actions → daily episode → Run workflow**, with an optional episode id and a
"stop after stage" choice (e.g. `rerank` for a cheap test).

Secrets to create (repo → Settings → Secrets and variables → Actions):

| Secret | What |
|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | output of `claude setup-token` (uses your Claude subscription) |
| `ZOTERO_API_KEY`, `ZOTERO_USER_ID` | read-only key and user id from zotero.org/settings/keys (library synced to zotero.org) |
| `NTFY_TOPIC` | optional: an ntfy.sh topic your phone subscribes to, for "episode ready" notifications |

- Models, pip packages and the state (papers already featured, embedding cache, key papers,
  Zotero snapshot) are kept between runs with the Actions cache.
- On a public repo the logs are public: the run uses `--quiet` (no paper titles, no Zotero
  matches). Artifacts of a public repo can be downloaded by any logged-in GitHub user.
- A day with nothing worth an episode ends cleanly ("No episode today"), not as a failure.
- arXiv sometimes throttles GitHub's shared IPs ("429 Too Many Requests"): requests are retried
  with growing waits, and if arXiv (or bioRxiv) stays down the episode is made from the other source.
- GitHub disables scheduled workflows after 60 days without commits on a public repo: push
  something from time to time.

---

## iOS app

`ios/` holds a SwiftUI app (iOS 26.1+, Xcode 26). It shows today's episode (summary, play
button, one card per paper with *why it matters to you*, the Zotero link, abstract/PDF links and
a button to play that paper's chapter), the history of episodes, the top 10 of each day and the
transcript. The player keeps playing in the background, has lock-screen controls (±15/30 s,
next/previous chapter), speed control, and remembers where you stopped in every episode.

**Downloads.** When the app finds a new episode it downloads the MP3 to the phone (~12 MB,
seconds on Wi-Fi) and plays it from there, offline; older episodes stream. While it downloads,
the episode's header is under a pink fog with the logo on top, coloured in from left to right
as the download advances. The 5 latest episodes of each topic are kept. The app looks for a new
episode when it starts, when you come back to it (at most once a minute) and when you pull down.

**Several topics.** The feed can hold several podcasts (`podcasts` in feed.json: id, name,
frequency, order, `collapsed`), e.g. the PhD topics daily and economics weekly. The app then shows
one foldable section per topic on both pages (Today: each topic's latest episode, still playable
when folded; Episodes: each topic's history). Less important topics can be folded by default;
the app remembers what you fold. With a single podcast there are no sections. The pipeline
itself still makes one podcast (its `id`, `topic`, `frequency`… are set in `config/podcast.yaml`);
several configs are on the roadmap.

**Style** follows the logo (`logau.png`): pale pink paper, leaf green, black ink outlines with a
coloured blob offset behind cards, a hand-drawn sound-wave squiggle (`Views/Theme.swift`, colours
in `Assets.xcassets`, light and dark variants).

It reads `feed.json` from the repo's rolling `feed` GitHub release (written by the daily run).
While none exists, debug builds show a bundled sample episode (`ios/Ausculta/Preview Content/`, voiced with
macOS `say`), with a second, weekly "Economics" topic to show the sections.

```bash
open ios/Ausculta.xcodeproj   # then ⌘R (iPhone simulator, "My Mac (Designed for iPad)", or your iPhone)
```

In Xcode, *Editor → Canvas* (⌥⌘↩) shows a live preview of the file being edited; every view has
a `#Preview` with the sample episode. Files added under `ios/Ausculta/` are picked up
automatically (synchronized folder).

---

## Repository structure

```
ausculta/
├── .github/workflows/
│   └── daily.yml           Daily run on GitHub Actions: install, caches, `ausculta run --quiet`,
│                           artifact upload, publish to GitHub Releases + feed.json, ntfy.
├── config/
│   ├── profile.yaml        Your research profile: interests, arXiv categories, bioRxiv subject
│   │                       areas, key papers, keyword/author boosts. Drives filtering and reranking.
│   └── podcast.yaml        One podcast's settings: fetch mode, bioRxiv window, Zotero anchors,
│                           models and effort, episode length, host names and voices, speech
│                           speed and pauses, MP3 bitrate.
├── src/ausculta/
│   ├── cli.py              Command line (`ausculta run | redo | publish | voice | usage`).
│   ├── pipeline.py         Runs the stages in order, saves every intermediate file, skips
│   │                       stages already done.
│   ├── config.py           Loads and validates the two YAML files.
│   ├── models.py           Shared data objects: Paper, Pick, Anchor, Script (segments → turns).
│   ├── store.py            SQLite (data/ausculta.sqlite): papers seen, papers already featured
│   │                       (never repeated), episodes, cached embeddings.
│   ├── publish.py          App files of an episode (entry.json, transcript.json) and feed.json
│   │                       merge; the uploads to GitHub Releases are done by the workflow.
│   ├── llm.py              Wrapper around `claude -p` (headless Claude Code): small prompt, no
│   │                       tools, JSON-schema output, retries, usage log in data/usage.jsonl.
│   ├── zotero.py           Zotero anchors: loads your library (web API in CI → local API →
│   │                       sqlite copy → snapshot), embeds it, proposes the closest papers per pick.
│   ├── sources/
│   │   ├── arxiv.py        arXiv RSS + API (rate-limited to 1 request / 3 s), normalised to Paper.
│   │   ├── biorxiv.py      bioRxiv API: new preprints of chosen subject areas, normalised to Paper.
│   │   ├── doi.py          Title + abstract of a key paper given by DOI (Zotero → bioRxiv →
│   │   │                   Semantic Scholar).
│   │   └── fulltext.py     Full text: arXiv HTML (math kept as LaTeX) or PDF; bioRxiv PDF.
│   ├── rank/
│   │   ├── embed.py        Stage 1: local SPECTER embeddings vs. your profile vector, + boosts.
│   │   └── rerank.py       Stage 2: Claude Haiku scores 30 abstracts, picks 1–3 with a reason,
│   │                       and summarises the top 10 (→ top10.md).
│   ├── script/
│   │   └── writer.py       One Sonnet call per paper segment + one for intro/outro; refusal
│   │                       fallback chain (fallback model → abstract only → skip); Zotero
│   │                       anchor candidates in the prompt, the model keeps ≤ 1 (`anchor_key`).
│   ├── prompts/
│   │   ├── rerank.md       System prompt of the reranker.
│   │   └── script.md       System prompt of the script writer (hosts, structure, writing for
│   │                       the ear, accuracy rules, length).
│   ├── tts/
│   │   ├── kokoro_tts.py   Kokoro-82M on CPU: one WAV per turn, per-host voice, speed per turn.
│   │   ├── markup.py       Speech markup of the script (emphasis, stress-marked hard words)
│   │   │                   → Kokoro/misaki input.
│   │   └── lexicon.yaml    Pronunciation fixes (respellings or phonemes) for jargon.
│   └── audio/
│       ├── assemble.py     Timeline with context-dependent pauses and reaction overlaps,
│       │                   stereo placement, ffmpeg finishing, MP3 with chapters.
│       └── ambience.py     Generated background: room tone + light crackling fire.
├── ios/                    iPhone app (SwiftUI).
│   ├── Ausculta.xcodeproj  Xcode project (synchronized folder: no file list to maintain).
│   ├── Info.plist          Background audio.
│   └── Ausculta/
│       ├── AuscultaApp.swift   Entry point.
│       ├── Models/Feed.swift   The feed.json contract: Feed, Episode, Paper, Chapter, TopEntry,
│       │                       Transcript.
│       ├── Services/       FeedStore (downloads + caches feed.json), Downloads (episode MP3s on
│       │                   the phone, with progress), AudioPlayer (AVPlayer, background audio,
│       │                   lock screen, chapters, listening positions).
│       ├── Views/          Today, Episodes, Episode, TopicSection (foldable topic), PaperCard,
│       │                   Top10, Transcript, Player, MiniPlayer, DownloadFog (logo progress);
│       │                   Theme (colours, ink cards, squiggle).
│       ├── Assets.xcassets App icon and artwork (from logau.png), colour palette.
│       └── Preview Content/  Sample feed, transcript and audio (debug builds and previews only).
├── tests/                  Unit tests (arXiv/bioRxiv parsing, text extraction, LLM output and
│                           refusal handling, script fallback chain, Zotero matching and
│                           anchors, audio assembly, prompts).
│                           No network or LLM calls.
├── data/                   (gitignored) database, caches, usage log, episodes.
├── logau.png               The logo (app icon, artwork, colours of the app).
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
- **Speech synthesis on CPU** runs at ~0.6–0.7× real time: a 16.6-minute episode took 11 minutes
  (Dec 2026). One early run took 88 minutes while the machine was busy and swapping, so schedule
  nightly runs when the machine is otherwise idle.
- **Zotero anchor similarity:** with SPECTER, a random paper's nearest library paper already has
  cosine ≈ 0.79 (median; 90th percentile 0.85), and a coincidental match can score higher than a
  genuine one (measured Dec 2026 on 300 candidates vs. a 214-item library). Hence: embeddings only
  propose candidates (≥ 0.80, top 3) and the script writer decides.
- **bioRxiv full text** comes from the PDF (HTML/XML are behind a bot check), so figure captions and
  page headers may leak into the text given to the script writer.
- **Kokoro has no emotion or emphasis control**: intonation comes from punctuation and the text.
  Emphasis markup only changes small, normally unstressed words. Dialogue models (Dia, Sesame
  CSM, VibeVoice, Higgs Audio) sound more human but need a GPU to be practical.
- **Background level** (`audio.ambience` in `config/podcast.yaml`) is set relative to the
  speech: tune `fire_db` / `room_db` by ear, or set `enabled: false`.
- **Weekends:** the RSS feed is empty on Saturday/Sunday; the API fallback covers the last
  `fetch.lookback_days` days.

---

## Roadmap

1. **Daily automation** — cron on this machine, or GitHub Actions (headless Claude Code with a
   token from `claude setup-token`, Kokoro on the runner's CPU).
2. **Podcast feed** — done for the app (GitHub Releases + feed.json); an RSS `feed.xml` next to
   it would also let any podcast app follow the show.
3. **Quality** — claim-checking pass against the papers, richer pronunciation dictionary,
   intro/outro music.
4. **iOS app (SwiftUI)** — done on sample data (see *iOS app*); next: publish the real feed,
   install on the iPhone / TestFlight, then 👍/👎 per paper.
5. **Multiple podcasts** — one config per podcast (topics, sources, frequency, length, voices);
   new source adapters (bioRxiv/medRxiv, PubMed, journal RSS, Semantic Scholar).
6. **Learning from feedback** — 👍/👎 update the profile and train a small reranker.
