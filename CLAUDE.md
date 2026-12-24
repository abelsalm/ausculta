# ausculta — notes for Claude Code

Personal daily podcast from new arXiv papers. See README.md for the full description,
pipeline and repository structure. **Keep README.md up to date** (quick start, app, structure tree,
usage, roadmap) whenever features or files change — the user asked for this explicitly.

## Who the podcast is for (use this to tune the profile, ranking and script prompts)
The listener is the user: first-year PhD student, applied maths / ML background (École des
Ponts), PhD "Positional information in complex tissues" at Institut Imagine — morphogenesis and
spatial organisation of tissues from high-resolution spatial transcriptomics. Full context is in
the global `~/.claude/CLAUDE.md` and the Obsidian vault (`Imagine/current important/Bibliography/`,
weekly `project mappping.canvas` in `Abel/TODO (currently)/`).
- **Most relevant topics** (the PhD is broadly "modelling transcriptomics in space"; information
  theory is the current focus, not the only one):
  - spatial transcriptomics methods and models of any kind (the largest part of the Zotero
    library): spatially variable genes, spatial domains, denoising / imputation, cell position
    prediction and mapping cells to space (LUNA, NovoSpaRc, CeLEry…), graph and topology-based
    methods, niches and cell–cell communication, integration;
  - ST technologies, atlases and datasets (MERFISH, Stereo-seq, Xenium; 4D / temporal ST).
    **Dataset papers rank higher when the data has:** a time dimension (time courses,
    development, live / 4D ST), many replicates of the same tissue or structure (needed to
    estimate P(g|x) and positional information), or perturbations of any kind (wound healing,
    injury / regeneration, CRISPR knock-outs, drugs, morphogen manipulation…). For such papers,
    the "why it matters" note and the script should say what the data offers (time points,
    number of replicates, perturbations) and whether it is public;
  - positional information / positional error, information theory of gene-expression patterns,
    mutual-information estimation and bounds;
  - morphogenesis modelling, morphogen gradients, physics of development, tissue scaling,
    collective cell motion, pattern formation, Drosophila gap genes;
  - ST through time (trajectories, live ST, developmental atlases) and perturbations read out
    by single-cell / ST (spatial perturb-seq, perturbation-response prediction);
  - optimal transport (incl. unbalanced OT theory), flow matching, diffusion models, MCMC —
    applied to spatial biology;
  - single-cell methods in general (clustering, representation learning).
  - Less central: neural cellular automata / complex systems; not wanted: 3D point clouds /
    general computer vision.
- **Path so far** (useful for "why it matters to you"): LUNA (DDPM predicting cell positions
  from transcriptomes) → diagnosed overfitting, so wary of big black-box models on small
  biological data → hierarchical / OT-in-expression-space modelling → spatial domains → PI/PE.
  Next: chain domains, reconstruction, time and perturbations on top of PI/PE.
- **Sources:** arXiv and bioRxiv (`sources/biorxiv.py`). Categories in `config/profile.yaml`
  were derived from the user's whole Zotero library (Dec 2026): categories of its arXiv/bioRxiv
  papers plus the themes of its 124 journal/conference papers (rationale in the YAML comments). In the first test with both sources,
  all 3 picks came from bioRxiv: much of the field lives there.
- **Zotero:** `zotero.py` reads the library (local API at `http://localhost:23119/api/users/0`,
  fallback: copy of `~/snap/zotero-snap/common/Zotero/zotero.sqlite`). Read-only, never modify it.
- **Key papers:** `config/profile.yaml` → `key_papers` (DOIs or arXiv ids) mirrors the "key
  papers" list of the Obsidian note `Imagine/current important/Bibliography/Bibliography.md`
  (14 papers, Dec 2026: methods and theory, not only data). When the user updates that note,
  update the YAML (and delete their entries from `data/key_papers.json` only if a DOI changed).
- **Language:** the episodes and the top 10 texts are in French (Dec 2026); the app's interface,
  the code and the docs are in English.
- **What the user asked for (Dec 2026):** always 3 papers in 20 minutes, time by relevance; a real
  podcast conversation, no forced story; sober intonation; the top 10 matters almost as much as
  the audio; ready in the morning.
- **Topics:** `config/profile.yaml` → `topics`; papers are scored on each one separately.
- **Script level:** do not assume strong maths. The hosts should define every quantity in words
  when it first appears (what it measures, intuition) and give the biological context; going
  into the method's details is welcome, as long as each step is explained.

## Environment
Machine-specific notes go in `CLAUDE.local.md` (gitignored, one per computer; the Mac used
for the iOS app has its own). The section below is the Linux workstation that runs the pipeline.
- Conda env `ausculta` (Python 3.12). Use
  `/home/asalmona/miniconda3/envs/ausculta/bin/python` / `.../bin/ausculta` / `.../bin/pytest`.
- CPU only (no NVIDIA GPU). torch is the CPU wheel.
- `ffmpeg` is installed system-wide. Hugging Face downloads were very slow here (Dec 2026): test the
  voices with the *voice test* workflow, not locally.

## Rules
- iOS app in `ios/` (SwiftUI, iOS 26.1+). Its data contract is `ios/Ausculta/Models/Feed.swift`
  (= feed.json, snake_case keys): keep it in sync with what the pipeline publishes. The feed is
  multi-topic (`podcasts` + `podcast` id per episode) even though the pipeline makes one podcast
  today: when "several podcasts" is implemented, publish into this same format. App style follows
  `logau.png` (pink paper, leaf green, ink outlines): use the colours of `Views/Theme.swift`.
- Publishing: `src/ausculta/publish.py` writes feed.json entries; `.github/workflows/daily.yml`
  uploads to GitHub Releases (`episode-<id>-<episode id>`, rolling `feed`: feed.json + history.json).
  Episode ids are the day, then `<day>-2`, `-3`… (`episodes.py`; standard library only, the workflow
  runs it before installing anything). `audio_version` in the feed must change with the audio: the
  app names its files by it. Don't change a podcast's
  `id` in config/podcast.yaml once published (it is in the tags and the feed).
- `history.py` (data/history.json): new episodes leave out all past picks and the top 10 of the
  same day's other episodes.
- Ratings: the app sends all its ratings to `ratings.yml` (`ratings.py`, standard library only).
  Never let workflow inputs reach a shell command directly: pass them through `env`.
- The app starts runs through the workflow's `workflow_dispatch` inputs and job/step names
  (`Generator.swift`, `GitHubActions.swift`): keep them in sync with `daily.yml`.
- LLM calls go through `src/ausculta/llm.py` → `claude -p` (headless Claude Code, user's
  subscription). Do not add the Anthropic API/SDK or API keys. Do not use `--bare` (it forces API-key auth).
  Keep calls minimal: custom system prompt, `--tools ""`, `--json-schema`, no session persistence.
- Minimise Claude usage while developing: rerun only the stage you need (`ausculta redo <stage>`,
  or delete one file in `data/episodes/<date>/`). Never rerun `script` just to test TTS/assembly.
- Prompts live in `src/ausculta/prompts/*.md`; schemas next to the code that uses them.
- Script turns are plain text, written as it is said; `tone` is a light direction for the voice.
- Big changes are tried on a branch with a trial episode (`.github/trial`) before going to main.
- Audio changes (pauses, ambience, ffmpeg chain) can be tested for free by reassembling
  existing clips; never regenerate the script or the clips for that.
- arXiv API: at most 1 request / 3 s (enforced in `sources/arxiv.py`).
- `data/` is gitignored. Commit locally; push only when the user says so.
- Commit messages: no `Co-Authored-By: Claude` line or other Claude attribution (the user wants
  to be the only author on GitHub).
- Tests (`pytest`) must not hit the network or call Claude.
