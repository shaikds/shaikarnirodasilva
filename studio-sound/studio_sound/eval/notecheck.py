"""Note-change checker: did the output keep the notes and their timing?

Compares input and output of a restoration (no clean reference needed):

- ``chroma_drift``  1 − energy-weighted mean cosine similarity of per-frame chroma
                    (pitch-class content). Catches changed / added / deleted notes.
- ``onset_drift``   1 − correlation of the onset-strength curves (spectral flux).
                    Catches moved, added or removed attacks.
- ``lag_ms``        global time shift between the onset curves.

A clip is flagged when any score exceeds its threshold. Thresholds are calibrated
on faithful pairs (clean vs lightly degraded: same notes) with
``python -m studio_sound.eval.calibrate``; see configs/eval/note_check.yaml.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml
from scipy import signal

from studio_sound.sim.dsp import resample

SR = 22050
N_FFT = 4096
HOP = 512
FMIN, FMAX = 55.0, 4200.0

DEFAULT_THRESHOLDS = {"chroma_drift": 0.15, "onset_drift": 0.5, "abs_lag_ms": 20.0}
THRESHOLD_FILE = Path(__file__).resolve().parents[2] / "configs" / "eval" / "note_check.yaml"


def load_thresholds(path: Path | None = None) -> dict:
    path = path or THRESHOLD_FILE
    if path.exists():
        data = yaml.safe_load(path.read_text()) or {}
        return {**DEFAULT_THRESHOLDS, **data.get("thresholds", {})}
    return dict(DEFAULT_THRESHOLDS)


def _spec(x):
    _, _, z = signal.stft(x, nperseg=N_FFT, noverlap=N_FFT - HOP, window="hann", boundary=None, padded=True)
    return np.abs(z)


_freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
_band = (_freqs >= FMIN) & (_freqs <= FMAX)
_pc = (np.round(12 * np.log2(np.maximum(_freqs, 1e-3) / 440.0)).astype(int) + 69) % 12


def chroma(mag: np.ndarray) -> np.ndarray:
    """(12, frames) pitch-class energy from log-compressed magnitudes, L2-normalised per frame."""
    m = np.log1p(100 * mag[_band])
    c = np.zeros((12, mag.shape[1]))
    np.add.at(c, _pc[_band], m)
    return c / (np.linalg.norm(c, axis=0, keepdims=True) + 1e-9)


def tonality(mag: np.ndarray) -> np.ndarray:
    """Per frame, 0 (flat, noise-like) … 1 (peaky, tonal): 1 − spectral flatness in the chroma band."""
    m = mag[_band] + 1e-9
    flat = np.exp(np.mean(np.log(m), axis=0)) / np.mean(m, axis=0)
    return np.clip(1.0 - flat / 0.5, 0.0, 1.0)  # white noise flatness ≈ 0.56


def onset_strength(mag: np.ndarray) -> np.ndarray:
    lm = np.log1p(100 * mag)
    flux = np.maximum(0.0, np.diff(lm, axis=1)).sum(axis=0)
    flux = np.concatenate([[0.0], flux])
    flux -= signal.medfilt(flux, 9)  # remove slow trends (noise floor changes)
    return np.maximum(flux, 0.0)


@dataclass
class NoteScores:
    chroma_drift: float
    onset_drift: float
    lag_ms: float

    def flags(self, thr: dict) -> list[str]:
        out = []
        if self.chroma_drift > thr["chroma_drift"]:
            out.append("notes")
        if self.onset_drift > thr["onset_drift"]:
            out.append("onsets")
        if abs(self.lag_ms) > thr["abs_lag_ms"]:
            out.append("timing")
        return out


WINDOW_S = 2.0  # scores are the worst 2 s window, so one changed note isn't averaged away


def _windows(n_frames: int):
    w = max(4, int(WINDOW_S * SR / HOP))
    if n_frames <= w:
        return [(0, n_frames)]
    return [(s, s + w) for s in range(0, n_frames - w + 1, w // 4)]


def compare(inp: np.ndarray, out: np.ndarray, sr: int) -> NoteScores:
    a, b = resample(np.asarray(inp, np.float32), sr, SR), resample(np.asarray(out, np.float32), sr, SR)
    n = min(len(a), len(b))
    ma, mb = _spec(a[:n]), _spec(b[:n])

    # per-frame chroma similarity, weighted by the louder side's frame energy
    ca, cb = chroma(ma), chroma(mb)
    ea, eb = (ma[_band] ** 2).sum(0), (mb[_band] ** 2).sum(0)
    # Input frames count by how *tonal* they are: in a rest the input holds only noise
    # and the (faithfully) silent output's chroma is meaningless. Notes are tonal, noise
    # is flat, so a deleted note still counts but restored silence does not.
    e = np.maximum(ea / (ea.max() + 1e-12) * tonality(ma), eb / (eb.max() + 1e-12))
    w = np.where(e > 1e-3, e, 0.0)  # ignore frames 30 dB below the loudest
    cos = (ca * cb).sum(0)

    # onset curves and the global lag between them
    oa, ob = onset_strength(ma), onset_strength(mb)
    lag_frames, lag_ms = _global_lag(oa, ob)
    ob_s = np.roll(ob, -lag_frames)

    chroma_drift, onset_drift = 0.0, 0.0
    w_tot = w.sum()
    for s, t in _windows(len(cos)):
        ww = w[s:t]
        if ww.sum() > 0.02 * w_tot:  # window has real signal
            chroma_drift = max(chroma_drift, float(1 - np.sum(ww * cos[s:t]) / ww.sum()))
        xa, xb = oa[s:t], ob_s[s:t]
        if xa.std() > 0.2 * oa.std() or xb.std() > 0.2 * ob.std():  # window has attacks on either side
            c = np.corrcoef(xa, xb)[0, 1] if xa.std() > 1e-9 and xb.std() > 1e-9 else 0.0
            onset_drift = max(onset_drift, 1 - max(float(c) if np.isfinite(c) else 0.0, 0.0))
    return NoteScores(chroma_drift, onset_drift, lag_ms)


def _global_lag(oa: np.ndarray, ob: np.ndarray) -> tuple[int, float]:
    if oa.std() < 1e-9 or ob.std() < 1e-9:
        return 0, 0.0
    max_lag = int(0.2 * SR / HOP)
    xc = signal.correlate(ob - ob.mean(), oa - oa.mean(), mode="full")
    mid = len(oa) - 1
    seg = xc[mid - max_lag: mid + max_lag + 1]
    k = int(np.argmax(seg))
    frac = 0.0
    if 0 < k < len(seg) - 1:
        den = seg[k - 1] - 2 * seg[k] + seg[k + 1]
        frac = 0.5 * (seg[k - 1] - seg[k + 1]) / den if den != 0 else 0.0
    lag = k - max_lag
    return lag, float((lag + frac) * HOP / SR * 1000)
