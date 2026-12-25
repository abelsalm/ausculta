"""Stage 5 — join the speech clips into one MP3 episode with chapters.

1. Timeline: each clip is placed after the previous one with a pause that depends
   on context (shorter after a question or a short reaction, longer between papers),
   plus a small random jitter. A short reaction ("D'accord.") starts slightly before the
   other host finishes, as in real conversation.
2. Stereo: each host is panned slightly left or right.
3. Ambience: a light generated room tone + focus noise + crackling fire under the voices
   (`audio/ambience.py`).
4. ffmpeg: gentle compression and a very light shared reverb on the voices, mix with
   the ambience, loudness normalisation (podcast standard), MP3 with chapter markers
   (also written to chapters.json for podcast apps and the future iOS app).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path

import numpy as np
import soundfile as sf

from ..config import AudioCfg, TtsCfg
from ..models import Script, Turn
from .ambience import bed


def is_reaction(turn: Turn, tts: TtsCfg) -> bool:
    words = turn.text.split()
    return 0 < len(words) <= tts.reaction_max_words and not turn.text.rstrip().endswith("?")


def gap(prev: Turn | None, cur: Turn | None, tts: TtsCfg, rng: np.random.Generator) -> float:
    """Seconds between the end of `prev` and the start of `cur` (negative = overlap)."""
    jitter = rng.uniform(-tts.pause_jitter, tts.pause_jitter)
    if prev is None or cur is None:
        return max(0.08, tts.pause_between_turns + jitter)
    if cur.speaker != prev.speaker and is_reaction(cur, tts):
        return -tts.reaction_overlap
    if is_reaction(prev, tts):
        base = tts.pause_after_reaction
    elif prev.text.rstrip().endswith("?"):
        base = tts.pause_after_question
    elif cur.speaker == prev.speaker:
        base = tts.pause_same_speaker
    else:
        base = tts.pause_between_turns
    return max(0.08, base + jitter)


def _pan(audio: np.ndarray, pan: float) -> np.ndarray:
    """Mono → (n, 2), constant power; pan in [-1 (left), 1 (right)]."""
    theta = (pan + 1) * np.pi / 4
    return np.stack([audio * np.cos(theta), audio * np.sin(theta)], axis=1) * np.sqrt(2)


def build_waveform(clips: list[list[Path]], tts: TtsCfg, script: Script | None = None,
                   audio_cfg: AudioCfg | None = None, seed: int = 0) -> tuple[np.ndarray, list[float]]:
    """Return (stereo voice track (n, 2), segment_start_times_in_seconds).

    Without `script`, clips are joined with the plain `pause_between_turns`.
    """
    sr, rng = tts.sample_rate, np.random.default_rng(seed)
    pan = audio_cfg.stereo_pan if audio_cfg else 0.0
    speakers = []
    if script:
        for seg in script.segments:
            for t in seg.turns:
                if t.speaker not in speakers:
                    speakers.append(t.speaker)
    placed, starts, t, prev = [], [], 0.0, None

    def side(name: str) -> float:
        # left, right, and the third in the middle
        return (-pan, pan, 0.0)[speakers.index(name) % 3] if len(speakers) > 1 else 0.0

    for si, seg in enumerate(clips):
        if si > 0:
            t += tts.pause_between_sections + rng.uniform(-tts.pause_jitter, tts.pause_jitter)
            prev = None
        starts.append(round(t, 3))
        for ci, clip in enumerate(seg):
            turn = script.segments[si].turns[ci] if script else None
            if ci > 0:
                t += gap(prev, turn, tts, rng) if script else tts.pause_between_turns
            audio, file_sr = sf.read(clip, dtype="float32")
            assert file_sr == sr, f"{clip} has sample rate {file_sr}, expected {sr}"
            p = side(turn.speaker) if turn else 0.0
            start = max(0, int(t * sr))
            placed.append((start, _pan(audio, p)))
            t = max(t, 0) + len(audio) / sr
            prev = turn
    n = max((i + len(a) for i, a in placed), default=0)
    wave = np.zeros((n, 2), np.float32)
    for i, a in placed:
        wave[i:i + len(a)] += a
    return wave, starts


def ffmetadata(script: Script, starts: list[float], duration: float, title: str) -> str:
    def esc(s: str) -> str:
        return "".join("\\" + c if c in "=;#\\\n" else c for c in s)

    lines = [";FFMETADATA1", f"title={esc(title)}", "artist=ausculta", "genre=Podcast"]
    for seg, start, end in zip(script.segments, starts, starts[1:] + [duration]):
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}",
                  f"END={int(end * 1000)}", f"title={esc(seg.title)}"]
    return "\n".join(lines) + "\n"


def _filters(audio_cfg: AudioCfg, ambience: bool) -> str:
    voice = []
    if audio_cfg.compress:
        voice.append("acompressor=threshold=0.1:ratio=2.5:attack=15:release=250:makeup=1.6")
    if audio_cfg.reverb:  # two faint early reflections ≈ a small, soft room
        voice.append("aecho=1.0:1.0:29|47:0.07|0.045")
    chain = f"[0:a]{','.join(voice) or 'anull'}[v]"
    if ambience:
        chain += ";[v][1:a]amix=inputs=2:duration=first:normalize=0[m]"
    final = f"loudnorm=I={audio_cfg.loudness_lufs}:TP=-1.5:LRA=11"
    return chain + f";[{'m' if ambience else 'v'}]{final}[out]"


def assemble(script: Script, clips: list[list[Path]], tts: TtsCfg, audio_cfg: AudioCfg,
             out_mp3: Path) -> float:
    """Write the MP3 and chapters.json next to it. Returns the duration in seconds."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found on PATH.")
    seed = zlib.crc32(script.episode_title.encode())
    voice, starts = build_waveform(clips, tts, script, audio_cfg, seed)
    sr = tts.sample_rate
    lead = 1.0  # seconds of ambience before the first word
    voice = np.concatenate([np.zeros((int(lead * sr), 2), np.float32), voice,
                            np.zeros((int(2.0 * sr), 2), np.float32)])
    starts = [0.0] + [s + lead for s in starts[1:]]
    duration = len(voice) / sr
    amb = audio_cfg.ambience
    with tempfile.TemporaryDirectory() as tmp:
        wav, bed_wav, meta = Path(tmp) / "voice.wav", Path(tmp) / "bed.wav", Path(tmp) / "meta.txt"
        sf.write(wav, voice, sr)
        inputs = ["-i", str(wav)]
        if amb.enabled:
            active = voice[np.abs(voice).max(axis=1) > 0.01]
            speech_rms = float(np.sqrt(np.mean(np.square(active)))) if len(active) else 0.1
            sf.write(bed_wav, bed(len(voice), sr, speech_rms, amb.room_db, amb.fire_db,
                                  amb.fade_s, seed, amb.focus_db), sr)
            inputs += ["-i", str(bed_wav)]
        meta.write_text(ffmetadata(script, starts, duration, script.episode_title))
        n_in = len(inputs) // 2
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", *inputs, "-i", str(meta),
             "-filter_complex", _filters(audio_cfg, amb.enabled), "-map", "[out]",
             "-map_metadata", str(n_in), "-map_chapters", str(n_in), "-ar", "44100", "-ac", "2",
             "-codec:a", "libmp3lame", "-b:a", audio_cfg.bitrate, "-id3v2_version", "3",
             str(out_mp3)],
            check=True,
        )
    chapters = [{"title": s.title, "paper_id": s.paper_id, "start_s": round(st, 2)}
                for s, st in zip(script.segments, starts)]
    out_mp3.with_name("chapters.json").write_text(json.dumps(chapters, indent=2))
    return duration
