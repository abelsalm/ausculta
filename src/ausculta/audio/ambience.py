"""Background ambience, generated procedurally (no audio files, no licences).

- Room tone: soft, slightly different noise on each channel, low-passed. Real
  recordings are never perfectly silent; this fills the pauses between turns.
- Fire: a low rumble whose loudness drifts slowly, plus sparse crackles (short
  decaying noise bursts, sometimes in small clusters) and rarer, deeper pops, each
  placed at a random point between left and right.

Levels are set relative to the speech level by the caller, so the bed stays light.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfilt


def _filt(x: np.ndarray, sr: int, kind: str, freq) -> np.ndarray:
    return sosfilt(butter(2, freq, btype=kind, fs=sr, output="sos"), x).astype(np.float32)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)))) or 1e-9


def _slow_drift(n: int, sr: int, rng: np.random.Generator, period_s: float = 4.0) -> np.ndarray:
    """Random positive envelope that changes over a few seconds (values ~0.6–1.0)."""
    k = max(2, int(n / (period_s * sr)) + 2)
    pts = rng.uniform(0.6, 1.0, k)
    return np.interp(np.linspace(0, k - 1, n), np.arange(k), pts).astype(np.float32)


def room_tone(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    """(n, 2) soft noise, unit RMS."""
    ch = [_filt(_filt(rng.standard_normal(n).astype(np.float32), sr, "lowpass", 1800),
                sr, "highpass", 60) for _ in range(2)]
    x = np.stack(ch, axis=1)
    return x / _rms(x)


def fire(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    """(n, 2) crackling fire, unit RMS."""
    out = np.zeros((n, 2), np.float32)
    # Rumble: low-passed noise with a slowly drifting loudness.
    rumble = _filt(rng.standard_normal(n).astype(np.float32), sr, "lowpass", 220)
    rumble *= _slow_drift(n, sr, rng)
    rumble /= _rms(rumble)
    out += 0.5 * np.stack([rumble, np.roll(rumble, sr // 50)], axis=1)

    def burst(length_s: float, decay_s: float, kind: str, freq) -> np.ndarray:
        m = max(8, int(length_s * sr))
        b = rng.standard_normal(m).astype(np.float32) * np.exp(-np.arange(m) / (decay_s * sr))
        return _filt(b, sr, kind, freq)

    seconds = n / sr
    events = []
    # Crackles: ~3 per second on average, a third of them in clusters of 2–5.
    for t in rng.uniform(0, seconds, int(3 * seconds)):
        events.append((t, rng.lognormal(-0.5, 0.6), burst(rng.uniform(0.004, 0.02),
                                                         rng.uniform(0.001, 0.004),
                                                         "highpass", 1500)))
        if rng.random() < 0.33:
            for dt in np.cumsum(rng.uniform(0.01, 0.06, rng.integers(1, 5))):
                events.append((t + dt, rng.lognormal(-1.0, 0.5),
                               burst(0.006, 0.0015, "highpass", 2500)))
    # Pops: deeper and rarer (~1 every 4 s).
    for t in rng.uniform(0, seconds, int(seconds / 4)):
        events.append((t, rng.lognormal(0.0, 0.4), burst(0.05, 0.012, "bandpass", (150, 900))))

    crackle = np.zeros((n, 2), np.float32)
    for t, amp, b in events:
        i = int(t * sr)
        if i >= n:
            continue
        b = b[: n - i] * amp
        pan = rng.uniform(0.2, 0.8)  # 0 = left, 1 = right
        crackle[i:i + len(b), 0] += np.cos(pan * np.pi / 2) * b
        crackle[i:i + len(b), 1] += np.sin(pan * np.pi / 2) * b
    out += crackle / _rms(crackle)
    return out / _rms(out)


def bed(n: int, sr: int, speech_rms: float, room_db: float, fire_db: float,
        fade_s: float, seed: int = 0) -> np.ndarray:
    """(n, 2) ambience at the given levels (dB relative to `speech_rms`), faded in and out."""
    rng = np.random.default_rng(seed)
    x = np.zeros((n, 2), np.float32)
    if room_db is not None:
        x += room_tone(n, sr, rng) * speech_rms * 10 ** (room_db / 20)
    if fire_db is not None:
        x += fire(n, sr, rng) * speech_rms * 10 ** (fire_db / 20)
    f = min(int(fade_s * sr), n // 2)
    if f > 0:
        ramp = np.linspace(0, 1, f, dtype=np.float32)[:, None]
        x[:f] *= ramp
        x[n - f:] *= ramp[::-1]
    return x
