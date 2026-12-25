"""Stage 7 — speech synthesis in French with Qwen3-TTS 1.7B, on CPU.

Each turn of the script becomes one WAV clip. Two methods (`tts.method`):

    design  the host's voice is described in words (VoiceDesign model), and each turn can have
            a light tone direction. The voice may drift a little from one turn to the next.
    clone   every turn copies one fixed sample per host (Base model): always the same voice,
            but no tone direction, the intonation comes from the text alone.

The model is slow on CPU, so the turns can be shared between several machines: `split` gives
each part its turns, and every part writes its clips under the same names.
"""

from __future__ import annotations

import math
import re
import time
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf
import yaml

from ..config import REPO_ROOT, Host, TtsCfg
from ..models import Script, Turn

LEXICON_PATH = Path(__file__).parent / "lexicon.yaml"
TOKENS_PER_S = 12.5       # audio tokens per second of speech
CHARS_PER_S = 15          # usual pace of spoken French, to spot a clip that went wrong
LONGEST_PIECE = 260      # characters voiced in one go, about 17 s
PIECE_GAP_S = 0.25       # silence between two pieces of a turn
SPEECH_RMS = 0.08         # every clip is brought to this level (turns come out uneven)


@dataclass(frozen=True)
class Line:
    segment: int
    index: int
    turn: Turn

    @property
    def name(self) -> str:
        return f"{self.segment:02d}_{self.index:03d}.wav"


def lines(script: Script) -> list[Line]:
    return [Line(si, ti, t) for si, s in enumerate(script.segments) for ti, t in enumerate(s.turns)]


def split(all_lines: list[Line], parts: int) -> list[list[Line]]:
    """Share the turns between `parts` machines so that all finish at about the same time:
    longest first, each to the least loaded. The same script always gives the same shares."""
    shares: list[list[Line]] = [[] for _ in range(parts)]
    load = [0] * parts
    for l in sorted(all_lines, key=lambda l: (-len(l.turn.text), l.name)):
        k = load.index(min(load))
        shares[k].append(l)
        load[k] += len(l.turn.text) + 15     # a short turn has a fixed cost too
    return [sorted(s, key=lambda l: l.name) for s in shares]


# ── Text and sound clean-up ──────────────────────────────────────────────────

def load_lexicon(path: Path = LEXICON_PATH) -> dict[str, str]:
    return yaml.safe_load(path.read_text()) or {}


def spoken(text: str, lexicon: dict[str, str]) -> str:
    """The turn's text as sent to the model: respellings applied, stray markdown removed."""
    text = re.sub(r"[*_`#]", "", text)
    for word in sorted(lexicon, key=len, reverse=True):
        text = re.sub(rf"(?<![\w-]){re.escape(word)}(?![\w-])", lexicon[word], text)
    return re.sub(r"\s+", " ", text).strip()


def expected_s(text: str) -> float:
    return len(text) / CHARS_PER_S


def plausible(seconds: float, text: str) -> bool:
    """False for a clip that stopped early, or went on babbling."""
    e = expected_s(text)
    return 0.45 * e - 0.3 <= seconds <= 1.9 * e + 2.0


def tidy(audio: np.ndarray, sr: int) -> np.ndarray:
    """Cut the silence at both ends (pauses are added at assembly) and even out the level."""
    audio = np.asarray(audio, dtype=np.float32)
    frame = max(1, sr // 100)
    n = len(audio) // frame
    if n == 0:
        return audio
    rms = np.sqrt(np.mean(np.square(audio[: n * frame].reshape(n, frame)), axis=1))
    loud = np.flatnonzero(rms > max(0.02 * rms.max(), 1e-4))
    if len(loud) == 0:
        return audio
    margin = 4   # 40 ms, so that soft first and last sounds are kept
    a, b = max(0, loud[0] - margin), min(n, loud[-1] + 1 + margin)
    level = float(np.sqrt(np.mean(np.square(rms[loud]))))
    out = audio[a * frame: b * frame] * min(SPEECH_RMS / level, 4.0)
    peak = float(np.abs(out).max())
    return out * (0.98 / peak) if peak > 0.98 else out


def pieces(text: str, longest: int = LONGEST_PIECE) -> list[str]:
    """A long turn cut between sentences into pieces of similar length: in one go, the voice
    drifts after some twenty seconds, up to becoming someone else's."""
    sentences = re.split(r"(?<=[.!?…])\s+(?=[A-ZÀ-ÝŒ«])", text)
    size = len(text) / max(1, math.ceil(len(text) / longest))
    out: dict[int, list[str]] = {}
    at = 0
    for s in sentences:          # each sentence goes to the piece its middle falls in
        out.setdefault(int((at + len(s) / 2) / size), []).append(s)
        at += len(s) + 1
    return [" ".join(p) for p in out.values()]


def median_pitch(audio: np.ndarray, sr: int) -> float | None:
    """Median pitch of the voice in Hz (autocorrelation); None when there is too little voice."""
    size, hop = int(0.085 * sr), int(0.04 * sr)
    lo, hi = sr // 350, sr // 65
    found = []
    for i in range(0, len(audio) - size, hop):
        w = audio[i: i + size] - audio[i: i + size].mean()
        if np.sqrt(np.mean(w ** 2)) < 0.4 * SPEECH_RMS:
            continue
        spectrum = np.fft.rfft(w, 2 * size)
        ac = np.fft.irfft(np.abs(spectrum) ** 2)[: hi + 1]
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.5 * ac[0]:
            found.append(sr / k)
    return float(np.median(found)) if len(found) >= 8 else None


# ── Model ────────────────────────────────────────────────────────────────────

class Voicer:
    """Loads the model once, then turns (host, text, tone) into audio."""

    def __init__(self, cfg: TtsCfg, hosts: list[Host]):
        import torch
        from huggingface_hub import snapshot_download
        from qwen_tts import Qwen3TTSModel

        self.cfg, self.torch = cfg, torch
        self.hosts = {h.name: h for h in hosts}
        name = cfg.design_model if cfg.method == "design" else cfg.clone_model
        for attempt in range(4):         # several machines ask at once: be patient
            try:
                path = snapshot_download(name)
                break
            except Exception:            # noqa: BLE001 — network errors have many types
                if attempt == 3:
                    raise
                time.sleep(20 * (attempt + 1))
        # float32: most CPUs have no fast bfloat16 (about 9 GB of memory).
        self.model = Qwen3TTSModel.from_pretrained(path, device_map="cpu", dtype=torch.float32)
        self.prompts = {}
        if cfg.method == "clone":
            for h in hosts:
                if not (h.sample and h.sample_text):
                    raise ValueError(f"host {h.name}: `clone` needs `sample` and `sample_text`")
                self.prompts[h.name] = self.model.create_voice_clone_prompt(
                    ref_audio=str(REPO_ROOT / h.sample), ref_text=h.sample_text)

    def likeness(self, host: str, audio: np.ndarray, sr: int) -> float:
        """How much a clip sounds like the host's sample: cosine similarity of the two voice
        fingerprints computed by the clone model (1 = same voice)."""
        print_ = lambda p: p[0].ref_spk_embedding.flatten().float()
        clip = self.model.create_voice_clone_prompt(ref_audio=(audio, sr), x_vector_only_mode=True)
        return float(self.torch.nn.functional.cosine_similarity(
            print_(clip), print_(self.prompts[host]), dim=0))

    def instruct(self, host: str, tone: str) -> str:
        base = f"{self.hosts[host].voice} {self.cfg.style}"
        return f"{base} {self.cfg.tone_template.format(tone=tone)}" if tone else base

    def _once(self, host: str, text: str, tone: str, seed: int) -> tuple[np.ndarray, int]:
        self.torch.manual_seed(seed)
        limit = int((1.9 * expected_s(text) + 3) * TOKENS_PER_S)   # stops a line that never ends
        common = dict(text=text, language=self.cfg.language, max_new_tokens=limit)
        if self.cfg.method == "clone":
            wavs, sr = self.model.generate_voice_clone(voice_clone_prompt=self.prompts[host], **common)
        else:
            wavs, sr = self.model.generate_voice_design(instruct=self.instruct(host, tone), **common)
        return tidy(wavs[0], sr), sr

    def say(self, host: str, text: str, tone: str = "") -> tuple[np.ndarray, int]:
        """The turn's audio, voiced piece by piece."""
        clips = [self._piece(host, p, tone) for p in pieces(text)]
        sr = clips[0][1]
        gap = np.zeros(int(PIECE_GAP_S * sr), np.float32)
        return np.concatenate([x for audio, _ in clips for x in (gap, audio)][1:]), sr

    def _piece(self, host: str, text: str, tone: str) -> tuple[np.ndarray, int]:
        """Tried again (another random draw) when its length makes no sense or when it is not
        the host's voice; if no try is right, the closest one is kept."""
        best, pitch, seed = None, self.hosts[host].pitch, self.hosts[host].seed
        if seed is None:
            seed = zlib.crc32(host.encode()) % 10_000
        for attempt in range(6):
            # The same seed for all turns of a host keeps the voice closer from turn to turn.
            audio, sr = self._once(host, text, tone, seed + attempt)
            hz = median_pitch(audio, sr) if pitch else None
            someone_else = hz is not None and not pitch[0] <= hz <= pitch[1]
            if self.cfg.method == "clone" and self.cfg.min_likeness and len(audio) > 1.5 * sr:
                someone_else |= self.likeness(host, audio, sr) < self.cfg.min_likeness
            odd = not plausible(len(audio) / sr, text)
            off = max(pitch[0] - hz, hz - pitch[1], 0.0) if hz is not None else 0.0
            rank = (someone_else + odd, off, abs(len(audio) / sr - expected_s(text)))
            if best is None or rank < best[0]:
                best = (rank, audio, sr)
            if not (someone_else or odd):
                break
            print(f"[tts] made again: {'other voice' if someone_else else 'odd length'}", flush=True)
        return best[1], best[2]


def synthesize(todo: list[Line], cfg: TtsCfg, hosts: list[Host], out_dir: Path, say=print) -> None:
    """Voice the given turns into `out_dir`. Clips already there are kept, so an interrupted
    run can be resumed."""
    out_dir.mkdir(parents=True, exist_ok=True)
    todo = [l for l in todo if not (out_dir / l.name).exists()]
    if not todo:
        return
    voicer, lexicon = Voicer(cfg, hosts), load_lexicon()
    speech = took = 0.0
    for i, l in enumerate(todo, 1):
        t0 = time.monotonic()
        audio, sr = voicer.say(l.turn.speaker, spoken(l.turn.text, lexicon), l.turn.tone)
        if sr != cfg.sample_rate:
            raise ValueError(f"the model gave {sr} Hz, tts.sample_rate is {cfg.sample_rate}")
        partial = out_dir / f".{l.name}"
        sf.write(partial, audio, sr, format="WAV")
        partial.rename(out_dir / l.name)      # a clip that exists is always complete
        speech, took = speech + len(audio) / sr, took + time.monotonic() - t0
        say(f"[tts] {i}/{len(todo)} turns, {speech:.0f} s of speech in {took / 60:.1f} min")


def clip_paths(script: Script, out_dir: Path) -> list[list[Path]]:
    """The clips of the whole script, by segment. Raises when some are missing."""
    missing = [l.name for l in lines(script) if not (out_dir / l.name).exists()]
    if missing:
        raise FileNotFoundError(f"{len(missing)} clip(s) missing: {', '.join(missing[:5])}")
    return [[out_dir / Line(si, ti, t).name for ti, t in enumerate(s.turns)]
            for si, s in enumerate(script.segments)]
