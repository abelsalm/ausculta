"""Stage 5 — join the speech clips into one MP3 episode with chapters.

Clips are concatenated in Python with silences between turns and longer ones
between segments, then encoded once with ffmpeg (mono MP3). Chapter markers
(one per segment) are written into the MP3's ID3 tags and to chapters.json,
for podcast apps and the future iOS app.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from ..config import AudioCfg, TtsCfg
from ..models import Script


def _silence(seconds: float, sr: int) -> np.ndarray:
    return np.zeros(int(seconds * sr), dtype=np.float32)


def build_waveform(clips: list[list[Path]], tts: TtsCfg) -> tuple[np.ndarray, list[float]]:
    """Return (audio, segment_start_times_in_seconds)."""
    sr = tts.sample_rate
    parts, starts, t = [], [], 0.0
    for si, seg in enumerate(clips):
        if si > 0:
            parts.append(_silence(tts.pause_between_sections, sr))
            t += tts.pause_between_sections
        starts.append(t)
        for ci, clip in enumerate(seg):
            if ci > 0:
                parts.append(_silence(tts.pause_between_turns, sr))
                t += tts.pause_between_turns
            audio, file_sr = sf.read(clip, dtype="float32")
            assert file_sr == sr, f"{clip} has sample rate {file_sr}, expected {sr}"
            parts.append(audio)
            t += len(audio) / sr
    return (np.concatenate(parts) if parts else np.zeros(0, np.float32)), starts


def ffmetadata(script: Script, starts: list[float], duration: float, title: str) -> str:
    def esc(s: str) -> str:
        return "".join("\\" + c if c in "=;#\\\n" else c for c in s)

    lines = [";FFMETADATA1", f"title={esc(title)}", "artist=ausculta", "genre=Podcast"]
    for seg, start, end in zip(script.segments, starts, starts[1:] + [duration]):
        lines += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}",
                  f"END={int(end * 1000)}", f"title={esc(seg.title)}"]
    return "\n".join(lines) + "\n"


def assemble(script: Script, clips: list[list[Path]], tts: TtsCfg, audio_cfg: AudioCfg,
             out_mp3: Path) -> float:
    """Write the MP3 and chapters.json next to it. Returns the duration in seconds."""
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg not found on PATH.")
    wave, starts = build_waveform(clips, tts)
    duration = len(wave) / tts.sample_rate
    with tempfile.TemporaryDirectory() as tmp:
        wav, meta = Path(tmp) / "episode.wav", Path(tmp) / "meta.txt"
        sf.write(wav, wave, tts.sample_rate)
        meta.write_text(ffmetadata(script, starts, duration, script.episode_title))
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-i", str(meta),
             "-map_metadata", "1", "-map_chapters", "1", "-ac", "1",
             "-codec:a", "libmp3lame", "-b:a", audio_cfg.bitrate, "-id3v2_version", "3",
             str(out_mp3)],
            check=True,
        )
    chapters = [{"title": s.title, "paper_id": s.paper_id, "start_s": round(st, 2)}
                for s, st in zip(script.segments, starts)]
    out_mp3.with_name("chapters.json").write_text(json.dumps(chapters, indent=2))
    return duration
