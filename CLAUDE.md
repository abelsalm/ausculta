# ausculta — notes for Claude Code

Personal daily podcast from new arXiv papers. See README.md for the full description,
pipeline and repository structure. **Keep README.md up to date** (status table, structure tree,
usage) whenever features or files change — the user asked for this explicitly.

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
