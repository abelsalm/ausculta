"""Stage 4 — speech synthesis with Kokoro-82M, locally on CPU.

Each turn of the script is synthesised with its host's voice, at a slowed
speed (config `tts.speed`), and saved as a WAV clip. The assembly stage then
joins the clips with pauses.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import soundfile as sf
import yaml

from ..config import ScriptCfg, TtsCfg
from ..models import Script

LEXICON_PATH = Path(__file__).parent / "lexicon.yaml"

_pipelines: dict = {}


def load_lexicon(path: Path = LEXICON_PATH) -> dict[str, str]:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    # Longest keys first so "GNNs" is replaced before "GNN".
    for word in sorted(lexicon, key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(word)}(?![\w-])", lexicon[word], text)
    return text


def _pipeline(lang_code: str):
    if lang_code not in _pipelines:
        from kokoro import KPipeline  # slow import (torch)
        _pipelines[lang_code] = KPipeline(lang_code=lang_code, repo_id="hexgrad/Kokoro-82M")
    return _pipelines[lang_code]


def synth(text: str, voice: str, cfg: TtsCfg) -> np.ndarray:
    chunks = [np.asarray(audio, dtype=np.float32)
              for _, _, audio in _pipeline(cfg.lang_code)(text, voice=voice, speed=cfg.speed)
              if audio is not None]
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def synthesize_script(script: Script, script_cfg: ScriptCfg, tts_cfg: TtsCfg,
                      out_dir: Path, progress=None) -> list[list[Path]]:
    """Synthesize every turn. Returns clip paths grouped by segment.

    Existing clips are reused, so an interrupted run can be resumed.
    """
    voices = {h.name: h.voice for h in script_cfg.hosts}
    lexicon = load_lexicon()
    out_dir.mkdir(parents=True, exist_ok=True)
    total = sum(len(s.turns) for s in script.segments)
    done, clips = 0, []
    for si, seg in enumerate(script.segments):
        seg_clips = []
        for ti, turn in enumerate(seg.turns):
            path = out_dir / f"{si:02d}_{ti:03d}.wav"
            if not path.exists():
                audio = synth(apply_lexicon(turn.text, lexicon), voices[turn.speaker], tts_cfg)
                sf.write(path, audio, tts_cfg.sample_rate)
            seg_clips.append(path)
            done += 1
            if progress:
                progress(done, total)
        clips.append(seg_clips)
    return clips
