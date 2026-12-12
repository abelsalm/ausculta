# ausculta — notes for Claude Code

Personal daily podcast from new arXiv papers. See README.md for the full description,
pipeline and repository structure. **Keep README.md up to date** (status table, structure tree,
usage) whenever features or files change — the user asked for this explicitly.

## Who the podcast is for (use this to tune the profile, ranking and script prompts)
The listener is the user: first-year PhD student, applied maths / ML background (École des
Ponts), PhD "Positional information in complex tissues" at Institut Imagine — morphogenesis and
spatial organisation of tissues from high-resolution spatial transcriptomics. Full context is in
the global `~/.claude/CLAUDE.md` and the Obsidian vault (`Imagine/current important/Bibliography/`,
weekly `project mappping.canvas` in `Abel/TODO (currently)/`).
- **Most relevant topics:** positional information / positional error (information theory of
  morphogen and gene-expression patterns), mutual-information estimation and bounds, spatial
  transcriptomics methods (spatially variable genes, spatial domains, denoising, cell spatial
  reconstruction), morphogenesis and morphogen gradients, tissue scaling, temporal dynamics of
  patterning, Drosophila gap genes, OT / flow matching / diffusion models for spatial biology.
- **Useful arXiv categories:** q-bio.QM, q-bio.TO, q-bio.GN, q-bio.MN, q-bio.CB,
  physics.bio-ph, cs.IT (math.IT), stat.ML, cs.LG. Much of the field is on bioRxiv, not arXiv:
  a bioRxiv source adapter is a high-value next step.
- **Key papers** for `config/profile.yaml` → `key_papers` (find arXiv ids; several are journal-only):
  Tkačik/Dubuis/Petkova/Gregor 2015 (PI, PE, readout precision — arXiv), Dubuis 2013,
  McGough & Gregor 2024, Petkova 2019, Serra 2025 & 2026, Müller 2019 (PI & tissue scaling),
  Nitzan 2026 (neighbourhood-informed PI), Gottardo 2023 (MaxSpin), Tkačik 2008.
- **Script level:** the listener knows information theory, probability and ML well — go deeper
  on methods/maths, explain the developmental-biology context more.

## Environment
- Conda env `ausculta` (Python 3.12; Kokoro deps don't support 3.13). Use
  `/home/asalmona/miniconda3/envs/ausculta/bin/python` / `.../bin/ausculta` / `.../bin/pytest`.
- CPU only (no NVIDIA GPU). torch is the CPU wheel.
- `ffmpeg` and `espeak-ng` are installed system-wide.

## Rules
- LLM calls go through `src/ausculta/llm.py` → `claude -p` (headless Claude Code, user's
  subscription). Do not add the Anthropic API/SDK or API keys. Do not use `--bare` (it forces API-key auth).
  Keep calls minimal: custom system prompt, `--tools ""`, `--json-schema`, no session persistence.
- Minimise Claude usage while developing: rerun only the stage you need (`ausculta redo <stage>`,
  or delete one file in `data/episodes/<date>/`). Never rerun `script` just to test TTS/assembly.
- Prompts live in `src/ausculta/prompts/*.md`; schemas next to the code that uses them.
- arXiv API: at most 1 request / 3 s (enforced in `sources/arxiv.py`).
- `data/` is gitignored. Commit locally; push only when the user says so.
- Tests (`pytest`) must not hit the network or call Claude.
