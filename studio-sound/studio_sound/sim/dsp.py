"""Signal-processing helpers for the damage simulator (NumPy, mono float32)."""

from __future__ import annotations

import math
import os
import subprocess
import tempfile
from fractions import Fraction

import numpy as np
import soundfile as sf
from scipy import signal


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64)) + 1e-20))


def frame_rms_db(x: np.ndarray, frame: int) -> np.ndarray:
    n = len(x) // frame
    if n == 0:
        return np.array([20 * math.log10(rms(x))])
    f = x[: n * frame].reshape(n, frame).astype(np.float64)
    return 10 * np.log10(np.mean(f**2, axis=1) + 1e-20)


def active_frames(x: np.ndarray, sr: int, floor_db: float = -50.0, rel_db: float = 40.0,
                  frame_s: float = 0.05) -> np.ndarray:
    """Boolean per 50 ms frame: above ``floor_db`` dBFS and within ``rel_db`` of the loudest frame."""
    e = frame_rms_db(x, max(1, int(frame_s * sr)))
    return e > max(floor_db, e.max() - rel_db)


def active_rms(x: np.ndarray, sr: int) -> float:
    """RMS over active frames only (so silence doesn't skew SNR or loudness)."""
    frame = max(1, int(0.05 * sr))
    mask = active_frames(x, sr)
    n = len(mask)
    if n == 0 or not mask.any() or len(x) < frame:
        return rms(x)
    f = x[: n * frame].reshape(n, frame)[mask]
    return rms(f.ravel())


def convolve(x: np.ndarray, h: np.ndarray) -> np.ndarray:
    """Linear convolution, output truncated to len(x)."""
    return signal.fftconvolve(x, h, mode="full")[: len(x)].astype(np.float32)


def direct_path_index(h: np.ndarray, rel: float = 0.3, refine_s: float = 0.0002, sr: int = 44100) -> int:
    """Index of the direct-path peak: first sample within ``rel`` of the max, then
    the local maximum over the next ``refine_s`` seconds (0.2 ms: enough for the
    few-sample spread of a fractional-delay direct path, too short to reach the
    first reflection, which arrives ≥ ~0.5 ms later in real rooms)."""
    a = np.abs(h)
    first = int(np.argmax(a >= rel * a.max()))
    end = min(len(a), first + max(1, int(refine_s * sr)))
    return first + int(np.argmax(a[first:end]))


def resample(x: np.ndarray, sr_in: int, sr_out: int) -> np.ndarray:
    if sr_in == sr_out:
        return x.astype(np.float32, copy=False)
    fr = Fraction(sr_out, sr_in).limit_denominator(1000)
    return signal.resample_poly(x, fr.numerator, fr.denominator).astype(np.float32)


def _biquad_shelf(kind: str, f0: float, gain_db: float, sr: int, q: float = 0.707) -> np.ndarray:
    """RBJ cookbook shelf as an SOS row."""
    a = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * f0 / sr
    alpha = math.sin(w0) / (2 * q)
    cw, sa = math.cos(w0), 2 * math.sqrt(a) * alpha
    if kind == "low":
        b = [a * ((a + 1) - (a - 1) * cw + sa), 2 * a * ((a - 1) - (a + 1) * cw), a * ((a + 1) - (a - 1) * cw - sa)]
        den = [(a + 1) + (a - 1) * cw + sa, -2 * ((a - 1) + (a + 1) * cw), (a + 1) + (a - 1) * cw - sa]
    else:
        b = [a * ((a + 1) + (a - 1) * cw + sa), -2 * a * ((a - 1) + (a + 1) * cw), a * ((a + 1) + (a - 1) * cw - sa)]
        den = [(a + 1) - (a - 1) * cw + sa, 2 * ((a - 1) - (a + 1) * cw), (a + 1) - (a - 1) * cw - sa]
    return np.array([*np.divide(b, den[0]), 1.0, den[1] / den[0], den[2] / den[0]])[None, :]


def shelf(x: np.ndarray, kind: str, f0: float, gain_db: float, sr: int) -> np.ndarray:
    """Zero-phase shelf (applied forward-backward, so the gain is doubled: halve it)."""
    sos = _biquad_shelf(kind, f0, gain_db / 2, sr)
    return signal.sosfiltfilt(sos, x).astype(np.float32)


def band_limit(x: np.ndarray, sr: int, highpass: float | None = None, lowpass: float | None = None,
               order: int = 4) -> np.ndarray:
    """Zero-phase Butterworth band limits (no time shift, keeps target alignment)."""
    y = x
    if highpass:
        y = signal.sosfiltfilt(signal.butter(order, highpass, "highpass", fs=sr, output="sos"), y)
    if lowpass and lowpass < sr / 2 * 0.99:
        y = signal.sosfiltfilt(signal.butter(order, lowpass, "lowpass", fs=sr, output="sos"), y)
    return np.asarray(y, dtype=np.float32)


def smooth_gain(target_gain_db: np.ndarray, sr: int, attack_s: float, release_s: float) -> np.ndarray:
    """One-pole attack/release smoothing of a per-sample gain curve (dB)."""
    a_att = math.exp(-1.0 / max(1.0, attack_s * sr))
    a_rel = math.exp(-1.0 / max(1.0, release_s * sr))
    out = np.empty_like(target_gain_db)
    g = target_gain_db[0]
    for i, t in enumerate(target_gain_db):  # gain going down = attack
        a = a_att if t < g else a_rel
        g = a * g + (1 - a) * t
        out[i] = g
    return out


def envelope_db(x: np.ndarray, sr: int, win_s: float) -> np.ndarray:
    """Per-sample RMS envelope in dB (moving average of power)."""
    w = max(1, int(win_s * sr))
    p = signal.fftconvolve(x.astype(np.float64) ** 2, np.ones(w) / w, mode="same")
    return 10 * np.log10(np.maximum(p, 1e-12))


def decimated_gain(x: np.ndarray, sr: int, fn, hop_s: float = 0.002) -> np.ndarray:
    """Evaluate a gain computer at a coarse hop and interpolate back (fast)."""
    hop = max(1, int(hop_s * sr))
    idx = np.arange(0, len(x), hop)
    g = fn(idx, hop)
    return np.interp(np.arange(len(x)), idx, g)


def xcorr_lag(ref: np.ndarray, y: np.ndarray, max_lag: int) -> int:
    """Lag (samples) such that y[n + lag] ≈ ref[n]."""
    n = min(len(ref), len(y))
    c = signal.fftconvolve(y[:n], ref[:n][::-1], mode="full")
    mid = n - 1
    lo, hi = max(0, mid - max_lag), min(len(c), mid + max_lag + 1)
    return int(np.argmax(c[lo:hi]) + lo - mid)


def shift_to(y: np.ndarray, lag: int, n: int) -> np.ndarray:
    """Return y advanced by ``lag`` samples, cropped/padded to length n."""
    y = y[lag:] if lag >= 0 else np.concatenate([np.zeros(-lag, y.dtype), y])
    if len(y) < n:
        y = np.concatenate([y, np.zeros(n - len(y), y.dtype)])
    return y[:n]


def codec_roundtrip(x: np.ndarray, sr: int, codec: str, bitrate_k: int) -> np.ndarray:
    """Encode + decode with ffmpeg (aac or opus), then undo the codec delay."""
    enc = {"aac": ("aac", "m4a", None), "opus": ("libopus", "ogg", 48000)}[codec]
    with tempfile.TemporaryDirectory() as d:
        src, mid, out = (os.path.join(d, n) for n in ("in.wav", f"mid.{enc[1]}", "out.wav"))
        peak = float(np.max(np.abs(x))) or 1.0
        scale = 0.99 / peak if peak > 0.99 else 1.0  # wav can't hold > 1.0
        sf.write(src, x * scale, sr, subtype="FLOAT")
        ar = ["-ar", str(enc[2])] if enc[2] else []
        run = lambda args: subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args],  # noqa: E731
                                          check=True, capture_output=True)
        run(["-i", src, "-c:a", enc[0], "-b:a", f"{bitrate_k}k", *ar, mid])
        run(["-i", mid, "-ar", str(sr), "-ac", "1", out])
        y, _ = sf.read(out, dtype="float32")
    y = y / scale
    lag = xcorr_lag(x, y, max_lag=int(0.1 * sr))
    return shift_to(y.astype(np.float32), lag, len(x))
