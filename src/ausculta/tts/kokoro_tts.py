"""Stage 4 — speech synthesis with Kokoro-82M, locally on CPU.

Each turn of the script is synthesised with its host's voice and saved as a WAV
clip. A host's voice is the main Kokoro voice with a small share of a second voice
of the same kind, chosen at random for each episode (and varying slightly from turn
to turn), so the hosts never sound exactly the same twice. The speed depends on the
turn's pace. A small bank of backchannels ("mm-hm", "yeah"…) is also synthesised
for each host; the assembly stage slips them into the other host's long turns.
"""

from __future__ import annotations

import random
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
import yaml

from ..config import Host, ScriptCfg, TtsCfg
from ..models import Script, Turn
from .markup import to_tts

LEXICON_PATH = Path(__file__).parent / "lexicon.yaml"

_pipelines: dict = {}


def load_lexicon(path: Path = LEXICON_PATH) -> dict[str, str]:
    with open(path) as f:
        return yaml.safe_load(f) or {}


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    """Script text (with markup) → Kokoro input, with pronunciation fixes."""
    return to_tts(text, lexicon)


def turn_speed(turn: Turn, key: str, cfg: TtsCfg) -> float:
    """Base speed × the writer's pace × a small deterministic jitter (stable across reruns)."""
    u = (zlib.crc32(f"{key}:{turn.text}".encode()) % 10_000) / 10_000  # in [0, 1)
    return cfg.speed * cfg.pace_factors.get(turn.pace, 1.0) * (1 + cfg.speed_jitter * (2 * u - 1))


def _pipeline(lang_code: str):
    if lang_code not in _pipelines:
        from kokoro import KPipeline  # slow import (torch)
        _pipelines[lang_code] = KPipeline(lang_code=lang_code, repo_id="hexgrad/Kokoro-82M")
    return _pipelines[lang_code]


@dataclass
class Blend:
    main: str
    partner: str | None
    share: float  # share of the partner voice

    def describe(self) -> str:
        return self.main if not self.partner else f"{self.main} + {self.share:.0%} {self.partner}"


def choose_blend(host: Host, seed: str) -> Blend:
    """Partner voice and share for one episode (deterministic for a given seed)."""
    if not host.blend_with:
        return Blend(host.voice, None, 0.0)
    rng = random.Random(f"{seed}:{host.name}")
    return Blend(host.voice, rng.choice(host.blend_with), rng.uniform(*host.blend_share))


def voice_pack(blend: Blend, lang_code: str, jitter: float = 0.0):
    """Kokoro voice tensor: (1 - s) × main + s × partner, with s = share ± jitter."""
    pipe = _pipeline(lang_code)
    main = pipe.load_single_voice(blend.main)
    if not blend.partner:
        return main
    s = min(max(blend.share + jitter, 0.0), 0.6)
    return (1 - s) * main + s * pipe.load_single_voice(blend.partner)


def host_lang(host: Host, cfg: TtsCfg) -> str:
    """Kokoro language of a host (its own, else the podcast's)."""
    return host.lang_code or cfg.lang_code


def synth(text: str, voice, cfg: TtsCfg, speed: float | None = None,
          lang_code: str | None = None) -> np.ndarray:
    """`voice`: a Kokoro voice name or a voice tensor (see `voice_pack`). `lang_code` picks
    the pronunciation (G2P) pipeline; default cfg.lang_code."""
    chunks = [np.asarray(audio, dtype=np.float32)
              for _, _, audio in _pipeline(lang_code or cfg.lang_code)(text, voice=voice,
                                                                       speed=speed or cfg.speed)
              if audio is not None]
    return np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)


def backchannel_path(out_dir: Path, host: str, index: int) -> Path:
    return out_dir / f"bc_{host}_{index:02d}.wav"


def synthesize_script(script: Script, script_cfg: ScriptCfg, tts_cfg: TtsCfg,
                      out_dir: Path, progress=None, say=None) -> list[list[Path]]:
    """Synthesize every turn, and each host's backchannel bank. Returns turn clip paths
    grouped by segment.

    Existing clips are reused, so an interrupted run can be resumed.
    """
    blends = {h.name: choose_blend(h, script.episode_title) for h in script_cfg.hosts}
    langs = {h.name: host_lang(h, tts_cfg) for h in script_cfg.hosts}
    if say:
        say("[tts] voices: " + "; ".join(f"{n} = {b.describe()}" for n, b in blends.items()))
    lexicon = load_lexicon()
    jitter_rng = random.Random(script.episode_title)
    out_dir.mkdir(parents=True, exist_ok=True)
    total = sum(len(s.turns) for s in script.segments)
    done, clips = 0, []
    for si, seg in enumerate(script.segments):
        seg_clips = []
        for ti, turn in enumerate(seg.turns):
            path = out_dir / f"{si:02d}_{ti:03d}.wav"
            jitter = jitter_rng.uniform(-tts_cfg.blend_jitter, tts_cfg.blend_jitter)
            if not path.exists():
                lang = langs[turn.speaker]
                voice = voice_pack(blends[turn.speaker], lang, jitter)
                audio = synth(apply_lexicon(turn.text, lexicon), voice, tts_cfg,
                              turn_speed(turn, f"{si}:{ti}", tts_cfg), lang_code=lang)
                sf.write(path, audio, tts_cfg.sample_rate)
            seg_clips.append(path)
            done += 1
            if progress:
                progress(done, total)
        clips.append(seg_clips)
    for name, blend in blends.items():
        for i, text in enumerate(tts_cfg.backchannels):
            path = backchannel_path(out_dir, name, i)
            if not path.exists():
                audio = synth(to_tts(text), voice_pack(blend, langs[name]), tts_cfg,
                              lang_code=langs[name])
                sf.write(path, audio, tts_cfg.sample_rate)
    return clips
