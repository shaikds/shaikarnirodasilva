"""Synthetic ingredients: stand-ins for real datasets in tests and offline previews.

None of this is training data. The synthetic "instrument" is a harmonic tone
sequence with known notes, which also lets the note-change checker be tested.
"""

from __future__ import annotations

import numpy as np


def midi_to_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def note_sequence(rng: np.random.Generator, seconds: float, sr: int, n_notes: int | None = None,
                  pitch_range=(48, 84), rest_prob: float = 0.15):
    """List of (onset_s, dur_s, midi) covering ``seconds``."""
    notes, t = [], 0.0
    while t < seconds - 0.1:
        dur = float(rng.uniform(0.15, 0.8))
        if rng.random() > rest_prob:
            notes.append((t, min(dur, seconds - t), int(rng.integers(*pitch_range))))
        t += dur
        if n_notes and len(notes) >= n_notes:
            break
    return notes


def render_notes(notes, seconds: float, sr: int, rng: np.random.Generator | None = None,
                 n_harmonics: int = 12, brightness: float = 1.2) -> np.ndarray:
    """Additive synthesis with an ADSR envelope; plucked-ish decay."""
    rng = rng or np.random.default_rng(0)
    out = np.zeros(int(seconds * sr), np.float64)
    for onset, dur, midi in notes:
        f0 = midi_to_hz(midi)
        n = int(dur * sr)
        t = np.arange(n) / sr
        env = np.minimum(1.0, t / 0.005) * np.exp(-t * rng.uniform(1.5, 4.0))
        env *= np.minimum(1.0, (dur - t) / 0.02).clip(0, 1)  # short release
        tone = np.zeros(n)
        for k in range(1, n_harmonics + 1):
            if f0 * k >= sr / 2:
                break
            tone += np.sin(2 * np.pi * f0 * k * t + rng.uniform(0, 2 * np.pi)) / k**brightness
        s = int(onset * sr)
        out[s:s + n] += (env * tone)[: len(out) - s]
    peak = np.max(np.abs(out)) or 1.0
    return (0.5 * out / peak).astype(np.float32)


def instrument(rng: np.random.Generator, seconds: float, sr: int) -> np.ndarray:
    return render_notes(note_sequence(rng, seconds, sr), seconds, sr, rng)


def colored_noise(rng: np.random.Generator, n: int, slope_db_per_oct: float = -3.0) -> np.ndarray:
    """Noise with a spectral tilt (0 = white, -3 = pink, -6 = brown)."""
    spec = np.fft.rfft(rng.standard_normal(n))
    f = np.arange(len(spec), dtype=np.float64)
    f[0] = 1.0
    spec *= f ** (slope_db_per_oct / 6.02)
    x = np.fft.irfft(spec, n)
    return (x / (np.std(x) + 1e-12) * 0.1).astype(np.float32)


def babble_like(rng: np.random.Generator, n: int, sr: int) -> np.ndarray:
    """Amplitude-modulated pink noise (crowd/traffic-like), no pitch content."""
    x = colored_noise(rng, n, -3.0)
    mod = 1 + 0.8 * np.sin(2 * np.pi * rng.uniform(0.5, 4) * np.arange(n) / sr)
    return (x * mod).astype(np.float32)


def exp_rir(rng: np.random.Generator, sr: int, rt60: float = 0.5, pre_delay_s: float = 0.005,
            drr_db: float = 3.0) -> np.ndarray:
    """Simple RIR: direct impulse + exponentially decaying noise tail."""
    n = int((pre_delay_s + rt60 * 1.2) * sr)
    d = int(pre_delay_s * sr)
    h = np.zeros(n, np.float32)
    h[d] = 1.0
    t = np.arange(n - d - 1) / sr
    tail = rng.standard_normal(len(t)) * np.exp(-6.91 * t / rt60)
    tail *= np.sqrt(10 ** (-drr_db / 10) / (np.sum(tail**2) + 1e-12))
    h[d + 1:] = tail
    return h


def mic_ir(rng: np.random.Generator, sr: int, n: int = 512) -> np.ndarray:
    """Short minimum-phase-ish device response: a few decaying resonances."""
    t = np.arange(n) / sr
    h = np.zeros(n)
    h[0] = 1.0
    for _ in range(3):
        f = rng.uniform(300, 8000)
        h += rng.uniform(0.05, 0.3) * np.sin(2 * np.pi * f * t) * np.exp(-t * rng.uniform(800, 3000))
    return (h / np.max(np.abs(h))).astype(np.float32)
