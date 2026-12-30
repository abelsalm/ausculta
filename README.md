<p align="center">
  <img src="logau.png" alt="ausculta logo: an ear on a sound wave" width="220">
</p>

<h1 align="center">ausculta</h1>

<p align="center"><em>ausculta! --- listen!</em> · Your research field, as a daily podcast made for you</p>

---

Every morning, **ausculta** reads the new arXiv and bioRxiv papers in your field, picks the 3
that matter most *to you*, links them to papers of your own Zotero library, and turns them into a
20-minute conversation in French between three hosts, with more time for the most relevant paper. You
listen in an iPhone app that also shows why each paper was picked, its links, the day's top 10
and the transcript.

It is **almost free to run**: filtering and speech synthesis run locally on CPU (or on GitHub's
free runners), and the LLM steps use your Claude subscription through Claude Code, not a
paid API.

<p align="center">
  <img src="docs/screenshots/today.png" alt="Today: the episode, its summary and the papers" width="19%">
  <img src="docs/screenshots/downloading.png" alt="A new episode downloading: the logo fills up" width="19%">
  <img src="docs/screenshots/player.png" alt="The player, with chapters" width="19%">
  <img src="docs/screenshots/top10.png" alt="The day's top 10 papers" width="19%">
  <img src="docs/screenshots/transcript.png" alt="The transcript" width="19%">
</p>
<p align="center"><sub>Today's episode · a new episode downloading · the player · the day's top 10 · the transcript</sub></p>

---

## Quick start

You need a GitHub account, a Claude subscription with [Claude Code](https://claude.com/claude-code)
installed, and (for the app) a Mac with Xcode.

1. **Fork this repository** on GitHub, and enable Actions in your fork (*Actions* tab).
2. **Describe your research** in `config/profile.yaml`: interests (plain text), topics, arXiv
   categories, bioRxiv subject areas, 10–30 key papers (arXiv ids or DOIs), keyword and author
   boosts. This is what makes the podcast yours. In `config/podcast.yaml` you can change the
   podcast's name and topic, the hosts and their voices, and the episode length.
3. **Add the secrets** (fork → *Settings → Secrets and variables → Actions*):

   | Secret | What |
   |---|---|
   | `CLAUDE_CODE_OAUTH_TOKEN` | run `claude setup-token` on your computer and paste the token |
   | `ZOTERO_API_KEY`, `ZOTERO_USER_ID` | optional: read-only key and user id from zotero.org/settings/keys |
   | `NTFY_TOPIC` | optional: an [ntfy.sh](https://ntfy.sh) topic your phone subscribes to ("new episode" notifications) |

4. **Make a first episode**: *Actions → daily episode → Run workflow*. It takes about 45 minutes.
   Each episode is published as a GitHub Release (MP3 + transcript). After that it runs every
   morning by itself, but GitHub often starts scheduled runs late: see *A reliable morning start*.
5. **Listen**: in the iPhone app (below), or download the MP3 from the Releases page.
   - App: in `ios/Ausculta/Services/Repo.swift`, set `name` to your fork (`<you>/ausculta`), open
     `ios/Ausculta.xcodeproj`, choose your team and a bundle id under *Signing & Capabilities*,
     plug in your iPhone and press ⌘R. You need iOS 26.1+; a paid Apple Developer account keeps
     the app installed for a year (a free one, 7 days).

Your fork is public, so its releases are public too (episodes, picked papers, and the titles of
the Zotero papers they are linked to). Logs hide paper titles.

### A reliable morning start

GitHub starts scheduled runs late, sometimes by hours, or skips them. The iPhone can start them on
time; the schedule stays as a backup that does nothing when the day already has an episode.

1. In the app, tap **+** on the Today page and follow the steps to save a GitHub token (a
   fine-grained one, for this repository only, with *Actions: Read and write*).
2. In Apple's Shortcuts app: *Automation → + → Time of Day*, e.g. 06:15 daily, *Run Immediately*,
   then choose the action **Make Today's Episode** (ausculta). The episode is ready about 45
   minutes later. arXiv publishes at midnight US Eastern (06:00 in Paris), so don't start earlier.

The **+** button also makes another episode whenever you want.

### Running it on your own computer instead

Linux or macOS, with `ffmpeg`, conda, 12 GB of free memory and Claude Code signed in:

```bash
conda create -n ausculta python=3.12 -y && conda activate ausculta
pip install --index-url https://download.pytorch.org/whl/cpu torch   # CPU-only torch
pip install -e ".[voice,dev]"
ausculta run                      # today's episode → data/episodes/<date>/episode.mp3
```

The first run downloads the embedding model (~440 MB) and Qwen3-TTS (~4.5 GB); on one computer the
speech alone takes a few hours for 20 minutes. For Zotero anchors
from the desktop app: Zotero → *Settings → Advanced → "Allow other applications on this computer
to communicate with Zotero"*, and set `zotero.sqlite_path` in `config/podcast.yaml` (used when
Zotero is closed); `zotero.enabled: false` turns anchors off.

---

## How it works

```
 arXiv  ─┐                                                   Zotero
 bioRxiv ┴► fetch ──► filter ──► rerank ──► fulltext ──► anchor ──► script ──► tts ──► assemble ──► publish
          ~400–900    local       Claude      HTML/PDF    local       Claude    Qwen3    ffmpeg      GitHub
           papers   embeddings    Haiku                  embeddings  Sonnet +   (CPU,    MP3 +       Releases
                      → 60         → 3                   → ≤3 cand.   Haiku    12 jobs)  chapters    → app
```

1. **fetch**: today's arXiv announcements for your categories (RSS; when empty, e.g. on weekends,
   the arXiv API over the last few days) and bioRxiv's new preprints of your subject areas.
2. **filter**: each title + abstract is embedded locally with SPECTER (trained on scientific
   papers) and compared with the papers you know: your Zotero library, your key papers and those
   you rated "underrated". A paper's score is its mean similarity to its 3 closest ones, plus
   keyword/author boosts, so it only has to resemble one part of your work. The best 5 papers of
   each topic of your profile always get in. Papers picked in an earlier episode are left out, and
   so is the whole top 10 of the day's other episodes (`data/history.json`). 60 papers go on.
3. **rerank**: Claude Haiku scores those 60 abstracts on each of your topics separately, then
   overall (what you can reuse first: method, model, theory, benchmark, dataset; then closeness to
   expression in space), knowing your past ratings. It picks the 3 best with
   *why it matters to you*, and summarises the day's top 10 (why chosen, or why not), in French.
4. **fulltext**: the picks' full text (arXiv HTML with LaTeX math, or PDF; bioRxiv PDF), without
   references, page banners and line numbers. Above 16,000 words the supplement is cut first, then
   the methods; the results, discussion and data availability are kept. If a paper can't be
   downloaded after several tries (bioRxiv limits requests per minute and says how long to wait; the
   log says why it failed), its abstract is used, its segment
   is shorter, and the hosts say so. The app shows which one it was.
5. **anchor**: up to 3 close papers of your Zotero library are proposed per pick; the script
   writer, who reads the full paper, keeps at most one genuine link.
6. **script**, in French. 20 minutes are shared by relevance: scores 9/9/9 give 6/6/6 minutes,
   9/7/5 give 9/6/3 (at most 4.5 for a paper read only from its abstract). For each paper Claude Sonnet first makes a teaching plan (the big picture, one idea,
   the steps of the method, at most 3 notions, one doubt), then the conversation, always in the
   same order: big picture, method step by step, results, assessment. One host explains, another
   is a sceptic, the third asks the simple questions, and they swap. A *test listener* (Claude Haiku), who hears only the conversation,
   retells it and says where they got lost; the unclear turns are then rewritten, once. Notions
   explained in an earlier episode are only recalled.
7. **tts**: Qwen3-TTS 1.7B voices each turn by copying one fixed recording per host
   (`config/voices/`, `method: clone`), so that a host keeps the same voice on all machines.
   (`method: design` makes a voice from a description, but a slightly different one at every
   turn.) It is slow on CPU, so 12 machines share the turns. A clip of absurd length, or that is
   not like the host's voice, is made again. Long turns are voiced a few sentences at a time.
8. **assemble**: pauses that depend on context, hosts panned left/right/middle, a generated background
   (room tone, soft noise, a crackling fire), compression, light reverb, −16 LUFS, stereo MP3 with
   one chapter per paper.
9. **publish** (in GitHub Actions): a release `episode-<podcast id>-<episode id>` with the MP3 and
   the transcript, and on the rolling `feed` release `feed.json` (all episodes) and `history.json`
   (papers already shown, notions explained). `ratings.json` is there too. The episode id is the
   day, then `<day>-2`, `<day>-3`… for more episodes the same day.

**Cost.** Filter and speech: free. LLM calls use `claude -p` (headless Claude Code) and
count against your Claude plan's limits, with no per-token bill. Each call is small: short custom
system prompt, no tools, no saved session, JSON output. `ausculta usage` shows the tokens used.

---

## The iPhone app

<p align="center"><em>SwiftUI, iOS 26.1+, in <code>ios/</code>.</em></p>

- **Today**: the latest episode, with its summary, a play button and one card per paper (why it
  matters to you, the Zotero link, abstract/PDF links, a button to play that paper's chapter),
  then the chapters, the day's top 10 and the transcript.
- **Episodes**: the history, with what you have listened to.
- **Top 10**: each paper's score, topic, summary and why it was chosen or not. Optional
  *Underrated* / *Overrated* buttons (tap again to take it back): the ratings are sent to the
  `ratings` workflow with your GitHub token, and guide the next rankings. They are stored on the
  `feed` release, so on a public repository **anyone can see them**.
- **Player**: background playback, lock-screen controls (±15/30 s, previous/next chapter), speed,
  and it remembers where you stopped in each episode.
- **Downloads**: a new episode is downloaded to the phone (~12 MB) and plays offline. While it
  downloads, the episode sits under a pink fog with the logo on top, coloured in from left to
  right as the download advances. The 5 latest episodes of each topic are kept, and those you
  have not played are downloaded too (after a few days without opening the app) and listed on the
  Today page.
- **New episode** (the **+** button): starts a run on GitHub and shows how far it is. If the day
  already has an episode, the new one uses other papers. The same action exists in Shortcuts, for a
  morning automation. The GitHub token stays in the iPhone's Keychain.
- **Several topics**: the feed can hold several podcasts (e.g. your PhD topics daily, economics
  weekly); the app then shows one foldable section per topic, and less important topics can be
  folded by default. The pipeline makes one podcast for now (its `id`, `topic` and `frequency`
  are in `config/podcast.yaml`).
- **Style** from the logo: pale pink paper, leaf green, black ink outlines with an offset coloured
  blob behind cards, a hand-drawn sound wave (`Views/Theme.swift`, light and dark).

The app looks for a new episode when it starts, when you come back to it, and when you pull
down. With no feed yet, debug builds show sample episodes. In Xcode, *Editor → Canvas* (⌥⌘↩)
shows a live preview of every screen. For screenshots, debug builds accept a launch argument
that opens a screen on the latest episode: `-screen episodes | player | top10 | transcript |
downloading | token | generate | generating` (e.g. `xcrun simctl launch booted com.abelsalmona.ausculta -screen player`).

---

## Command line

```bash
ausculta run                      # today's episode, all stages
ausculta run --until rerank       # stop after a stage (fetch, filter, rerank, fulltext, anchor, script, tts, assemble)
ausculta run --quiet              # hide paper titles and Zotero matches (public CI logs)
ausculta run --mode api --lookback 4   # force the arXiv API over the last 4 days
ausculta redo script              # redo the script (and tts + assemble) for today
ausculta tts --part 1 --parts 8   # voice a share of the script (several machines)
ausculta assemble                 # join the clips into episode.mp3
ausculta voice "Un texte"         # hear the hosts' voices
ausculta publish --base-url URL --feed feed.json   # app files of an episode + add it to feed.json (CI)
ausculta history                  # how many papers were already shown (left out of new episodes)
ausculta usage                    # Claude token usage so far
pytest                            # tests (no network, no LLM calls)
```

Every stage writes to `data/episodes/<episode>/` and is **skipped if its output exists**: read
`ranked.json` or `script.md`, delete what you want redone, rerun.

| File | Content |
|---|---|
| `candidates.json`, `filtered.json` | all fetched papers; the 60 papers kept by the embedding filter |
| `ranked.json`, `top10.md` | the picks with *why* and every candidate's score; the day's top 10 |
| `fulltext/<id>.txt`, `anchors.json` | text given to the script writer; Zotero candidates per pick |
| `script.json`, `script.md` | the script (structured / readable) |
| `papers.json` | the papers of the script, as shown in the app |
| `clips/` | one WAV per spoken turn (TTS resumes from here) |
| `episode.mp3`, `chapters.json`, `episode.json` | the episode; chapter times; metadata and links |
| `publish/` | `entry.json` (the episode in feed.json) and `transcript.json` |

### GitHub Actions notes

- The embedding model, pip packages and the state (papers already featured, embedding cache, key
  papers, Zotero snapshot) are kept between runs with the Actions cache.
- Artifacts of a public repo are public: the papers' texts are never put in them.
- *voice test* workflow: three sets of voices for the hosts (one sample each) and a short scene with each, on the `voice-test` release.
- *Trial episode*: on a branch other than main, push a change to `.github/trial`. The episode goes
  to the `trial` release and not to the app.
- *app check* workflow: checks that the iPhone app compiles.
- A run started by hand makes a new episode for today (Paris time, `TZ` in `daily.yml`). Options:
  an existing episode id to remake and replace it, "only if missing", and a "stop after stage"
  choice (e.g. `rerank` for a cheap test).
- A day with nothing worth an episode ends cleanly ("No episode today").
- arXiv sometimes throttles GitHub's IPs (429): requests are retried, and if one source stays
  down the episode is made from the other.
- GitHub disables scheduled workflows after 60 days without commits on a public repo: push
  something from time to time.

---

## Repository structure

```
ausculta/
├── .github/
│   ├── workflows/          daily.yml (plan → write → voice ×12 → episode), ratings.yml (saves the
│   │                       app's ratings), voice-test.yml, app-check.yml (compiles the app),
│   │                       publish-trial.yml (adds a finished trial to the app's feed).
│   ├── scripts/            get-feed.sh (downloads the published feed, history and ratings),
│   │                       voice_test.py (the two voice methods on a short scene).
│   ├── trial               Change it on a branch to make a trial episode.
│   └── publish-trial       Put a trial's run number in it (on a branch) to add that trial to the app.
├── config/
│   ├── profile.yaml        Your research profile: interests, topics, categories, key papers, boosts.
│   └── podcast.yaml        One podcast: id/topic for the app, sources, models, length, hosts
│                           (character and voice), pauses, audio.
├── src/ausculta/
│   ├── cli.py              Command line.
│   ├── pipeline.py         Runs the stages in order, saves every file, skips stages done.
│   ├── episodes.py         Episode ids (several a day), and what a GitHub run should make.
│   ├── history.py          data/history.json: papers already shown, notions already explained.
│   ├── ratings.py          data/ratings.json: your underrated / overrated top 10 papers.
│   ├── config.py           Loads and validates the YAML files.
│   ├── models.py           Shared data objects: Paper, Pick, Anchor, Script.
│   ├── store.py            SQLite: papers seen and featured (never repeated), embeddings.
│   ├── llm.py              `claude -p` wrapper: small prompt, no tools, JSON schema, retries,
│   │                       usage log.
│   ├── zotero.py           Library (web API → local API → sqlite copy → snapshot), anchors.
│   ├── publish.py          The app's files: entry.json, transcript.json, feed.json merge.
│   ├── sources/            arxiv.py (RSS + API, 1 request / 3 s), biorxiv.py, doi.py (key
│   │                       papers), fulltext.py (HTML / PDF, clean-up, sections).
│   ├── rank/               embed.py (SPECTER filter), rerank.py (Haiku: scores by topic, picks, top 10).
│   ├── script/writer.py    Per paper: plan + conversation, test listener, corrections; time per
│   │                       paper; intro/outro; refusal fallbacks; anchor.
│   ├── prompts/            rerank.md, script.md, listener.md, revise.md (system prompts).
│   ├── tts/                qwen.py (Qwen3-TTS, shares between machines, clip checks), lexicon.yaml
│   │                       (respellings).
│   └── audio/              assemble.py (timeline, pauses, stereo, ffmpeg, chapters),
│                           ambience.py (generated background).
├── ios/                    iPhone app.
│   ├── Ausculta.xcodeproj  Xcode project (synchronized folder: new files are picked up).
│   └── Ausculta/
│       ├── Models/Feed.swift   The feed.json contract.
│       ├── Services/       Repo (your GitHub repository), FeedStore (feed + cache), Downloads
│       │                   (MP3s on the phone, progress), AudioPlayer (playback, lock screen,
│       │                   chapters, positions), Generator + GitHubActions + TokenStore (start
│       │                   and follow a run), Ratings (underrated / overrated), GenerateEpisodeIntent (Shortcuts action).
│       ├── Views/          Today, Episodes, Episode, TopicSection, PaperCard, Top10,
│       │                   Transcript, Player, MiniPlayer, DownloadFog, Generate, Theme.
│       ├── Assets.xcassets Icon, artwork and colours (from logau.png).
│       └── Preview Content/  Sample feed and audio (debug builds and previews only).
├── docs/screenshots/       App screenshots used in this README.
├── tests/                  Unit tests, no network or LLM calls.
├── logau.png               The logo.
├── CLAUDE.md               Notes for Claude Code.
└── pyproject.toml
```

---

## Known issues

- **Safety-classifier false positives**: Claude Sonnet sometimes refuses ordinary ML-for-biology
  papers (e.g. generative design of sequences or molecules). A refused paper is retried with
  `script.refusal_fallback_model`, then with its abstract only, then skipped; the episode is
  still made.
- **CPU speed**: embedding ~300 new papers takes ~2 min the first time (then cached). Speech is
  several times slower than real time on GitHub's runners, hence the 12 parallel jobs.
- **SPECTER separates topics poorly** (it sees "spatial biology", not the precise question): the
  topic lists of the filter are a safety net, the reranker does the real sorting by topic.
- **Zotero anchors**: with SPECTER, a random paper's nearest library paper already has cosine
  ≈ 0.79, so similarity alone can't tell a real link from a coincidence. Embeddings only propose
  candidates (≥ 0.80, top 3); the script writer decides.
- **bioRxiv full text** comes from the PDF (for new preprints the web page and the RSS feeds only
  have the abstract): figures are not seen, and tables can come out garbled.
- **Voices**: with `tts.method: design` a host's voice can drift a little from turn to turn; with
  `clone` it is fixed but there is no tone direction.
- **Background level**: tune `audio.ambience` in `config/podcast.yaml` by ear, or disable it.

---

## Roadmap

| Next | |
|---|---|
| RSS `feed.xml` next to feed.json, to follow the show in any podcast app | 📋 |
| Several podcasts: one config per topic (sources, frequency, length, voices); PubMed, journals | 📋 |
| TestFlight build of the app | 📋 |
| Quality: claim-checking pass against the papers, intro music | 📋 |
