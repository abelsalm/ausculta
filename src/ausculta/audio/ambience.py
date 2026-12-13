"""Background ambience, generated procedurally (no audio files, no licences).

- Room tone: soft, slightly different noise on each channel, low-passed. Real
  recordings are never perfectly silent; this fills the pauses between turns.
- Focus noise: smooth brown/pink noise (the "focus" sound of study playlists), its
  loudness drifting very slowly.
- Fire: a low rumble whose loudness drifts slowly; a soft flickering hiss; crackles
  (short decaying noise bursts, often in small clusters) whose density rises and falls
  over tens of seconds; rarer, deeper pops; and every minute or two a log settling
  (a soft thump followed by a burst of crackles). Each sound is placed at a random
  point between left and right.

Levels are set relative to the speech level by the caller, so the bed stays light.
"""

from __future__ import annotations

import numpy as np
from scipy.signal import butter, sosfilt


def _filt(x: np.ndarray, sr: int, kind: str, freq) -> np.ndarray:
    top = 0.45 * sr  # stay below the Nyquist frequency at low sample rates
    freq = tuple(min(f, top * (0.9 if i == 0 else 1)) for i, f in enumerate(freq)) \
        if isinstance(freq, tuple) else min(freq, top)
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


def focus_noise(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    """(n, 2) smooth brown/pink noise, unit RMS."""
    ch = []
    for _ in range(2):
        white = rng.standard_normal(n).astype(np.float32)
        brown = _filt(np.cumsum(white) / np.sqrt(sr), sr, "highpass", 40)   # ~1/f² spectrum
        pinkish = _filt(white, sr, "lowpass", 900)
        x = brown / _rms(brown) + 0.5 * pinkish / _rms(pinkish)
        ch.append(_filt(x, sr, "lowpass", 3000))
    x = np.stack(ch, axis=1) * _slow_drift(n, sr, rng, period_s=20.0)[:, None]
    return x / _rms(x)


def fire(n: int, sr: int, rng: np.random.Generator) -> np.ndarray:
    """(n, 2) crackling fire, unit RMS."""
    out = np.zeros((n, 2), np.float32)
    # Rumble: low-passed noise with a slowly drifting loudness.
    rumble = _filt(rng.standard_normal(n).astype(np.float32), sr, "lowpass", 220)
    rumble *= _slow_drift(n, sr, rng)
    rumble /= _rms(rumble)
    out += 0.5 * np.stack([rumble, np.roll(rumble, sr // 50)], axis=1)
    # Hiss: soft high-band noise with a fast, irregular flicker.
    hiss = _filt(rng.standard_normal((n, 2)).astype(np.float32).T, sr, "bandpass", (2000, 6000)).T
    flicker = _slow_drift(n, sr, rng, period_s=0.08) ** 3
    hiss = hiss * flicker[:, None]
    out += 0.3 * hiss / _rms(hiss)

    def burst(length_s: float, decay_s: float, kind: str, freq) -> np.ndarray:
        m = max(8, int(length_s * sr))
        b = rng.standard_normal(m).astype(np.float32) * np.exp(-np.arange(m) / (decay_s * sr))
        return _filt(b, sr, kind, freq)

    seconds = n / sr
    events = []
    # Crackle density rises and falls over ~30 s (between ~1.5 and ~5 per second):
    # draw candidate times at the top rate and keep each with probability density/top.
    density = _slow_drift(n, sr, rng, period_s=30.0)          # 0.6–1.0
    density = 1.5 + (density - 0.6) / 0.4 * 3.5
    cand = rng.uniform(0, seconds, int(5 * seconds))
    keep = rng.random(len(cand)) < density[np.minimum((cand * sr).astype(int), n - 1)] / 5
    for t in cand[keep]:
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
    # A log settling every 40–120 s: a soft low thump, then a short burst of crackles.
    t = rng.uniform(20, 60)
    while t < seconds:
        events.append((t, 1.6, burst(0.25, 0.06, "bandpass", (50, 220))))
        for dt in np.sort(rng.uniform(0.02, 0.6, rng.integers(6, 15))):
            events.append((t + dt, rng.lognormal(-0.3, 0.5), burst(rng.uniform(0.004, 0.02),
                                                                  0.003, "highpass", 1200)))
        t += rng.uniform(40, 120)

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


def bed(n: int, sr: int, speech_rms: float, room_db: float | None, fire_db: float | None,
        fade_s: float, seed: int = 0, focus_db: float | None = None) -> np.ndarray:
    """(n, 2) ambience at the given levels (dB relative to `speech_rms`), faded in and out."""
    rng = np.random.default_rng(seed)
    x = np.zeros((n, 2), np.float32)
    if room_db is not None:
        x += room_tone(n, sr, rng) * speech_rms * 10 ** (room_db / 20)
    if fire_db is not None:
        x += fire(n, sr, rng) * speech_rms * 10 ** (fire_db / 20)
    if focus_db is not None:
        x += focus_noise(n, sr, rng) * speech_rms * 10 ** (focus_db / 20)
    f = min(int(fade_s * sr), n // 2)
    if f > 0:
        ramp = np.linspace(0, 1, f, dtype=np.float32)[:, None]
        x[:f] *= ramp
        x[n - f:] *= ramp[::-1]
    return x
