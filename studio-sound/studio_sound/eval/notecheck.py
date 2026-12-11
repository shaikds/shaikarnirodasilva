"""Note-change checker: did the output keep the notes and their timing?

Compares input and output of a restoration (no clean reference needed). Works for any instrument, drums
included: there is no pitch or chroma assumption.

Principle: a faithful restoration is, to first order, a linear time-invariant filter of the damaged input (mic EQ,
room reverb) plus additive noise or bleed. We fit the filter that best predicts the input from the output over the
whole clip (Welch cross-spectrum, re-fitted without outlier frames) and ask where, locally, the *complex*
(phase-coherent) agreement breaks. Seven evidence scores, each divided by a calibrated scale; the clip's score is
the largest, and it is flagged when the score exceeds the threshold (1.0 = the rate of false flags on faithful pairs
was set at calibration; see ``configs/eval/note_check.yaml``).

    lag    global time shift (GCC-PHAT, ms)                                     -> "timing"
    rAd    mismatch relative to input energy: pitch change or moved note        -> "changed"
    rYd    mismatch relative to predicted energy: muted / deleted material      -> "removed"
    hole   output silent for 0.2-1.5 s inside a phrase while the input is active -> "removed"
    gd     coherent gain drop: output holds content the input lacks (noise only -> "added"
    gdn    adds variance, so it cannot cause a gain drop)                        -> "added"
    tex    output cells >10 dB above the input at fine frequency resolution     -> "added"

Window statistics are compared with the clip's own typical level, so damage present everywhere (reverb, noise) is
discounted. Found by an automated search (Karpathy-style autoresearch) on 400 simulated pairs from RawStems
(drums, guitar/bass, keys/synth/orchestra) and checked once on held-out songs; see docs/experiments.md.
Known weak spot: a *quiet added* note (about 10 dB below its surroundings) is mostly missed.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import yaml
from scipy import ndimage as ndi
from scipy import signal

SR = 22050
FEATURES = ("lag", "rAd", "rYd", "gd", "gdn", "hole", "tex")
FLAG_NAME = {"lag": "timing", "rAd": "changed", "rYd": "removed", "hole": "removed",
             "gd": "added", "gdn": "added", "tex": "added"}

# scales: "lag" is a physical constant (6 ms; faithful pairs stay under ~2 ms); the others are the 2nd-highest
# value among the faithful calibration pairs, so each evidence gets about the same share of the false-flag budget.
DEFAULT_THRESHOLDS = {
    "score": 1.694,
    "scales": {"lag": 6.0, "rAd": 0.955, "rYd": 22.2, "gd": 0.542, "gdn": 2.56, "hole": 0.0109, "tex": 25.0},
}
THRESHOLD_FILE = Path(__file__).resolve().parents[2] / "configs" / "eval" / "note_check.yaml"


def load_thresholds(path: Path | None = None) -> dict:
    path = path or THRESHOLD_FILE
    thr = {"score": DEFAULT_THRESHOLDS["score"], "scales": dict(DEFAULT_THRESHOLDS["scales"])}
    if path.exists():
        data = yaml.safe_load(path.read_text()) or {}
        t = data.get("thresholds", {})
        if "score" in t:
            thr["score"] = float(t["score"])
        thr["scales"].update({k: float(v) for k, v in (t.get("scales") or {}).items()})
    return thr


def _stft(x, n_fft, hop):
    pad = n_fft // 2
    x = np.pad(x, (pad, pad), mode="reflect")
    n = 1 + (len(x) - n_fft) // hop
    idx = np.arange(n_fft)[None, :] + hop * np.arange(n)[:, None]
    return np.fft.rfft(x[idx] * np.hanning(n_fft + 1)[:-1], axis=1).T


def _gcc_lag(a, b, maxms=150.0):
    """Lag in ms of a relative to b (a(t) = b(t-lag)), GCC-PHAT in 100-6000 Hz, parabolic refinement."""
    n = len(a)
    N = 1 << int(np.ceil(np.log2(2 * n)))
    X = np.fft.rfft(a, N) * np.conj(np.fft.rfft(b, N))
    X /= np.abs(X) + 1e-9 * np.abs(X).max() + 1e-20
    f = np.fft.rfftfreq(N, 1 / SR)
    X *= (f > 100) & (f < 6000)
    c = np.fft.irfft(X, N)
    m = int(maxms / 1000 * SR)
    seg = np.concatenate([c[-m:], c[: m + 1]])
    k = int(np.argmax(seg))
    fr = 0.0
    if 0 < k < len(seg) - 1:
        den = seg[k - 1] - 2 * seg[k] + seg[k + 1]
        fr = 0.5 * (seg[k - 1] - seg[k + 1]) / den if den != 0 else 0.0
    return (k - m + fr) / SR * 1000.0


def _wiener(a, b, nfft=8192, hop=2048, tail=0.35, pre=0.02, iters=2):
    """Prediction of ``a`` from ``b`` by a clip-global FIR (Welch H = Sab/Sbb), re-fitted without outlier frames."""
    n = len(a)
    hw = np.hanning(nfft + 1)[:-1]

    def frames(x):
        xx = np.pad(x, (nfft // 2, nfft // 2), mode="reflect")
        m = 1 + (len(xx) - nfft) // hop
        return xx[np.arange(nfft)[None, :] + hop * np.arange(m)[:, None]]

    A = np.fft.rfft(frames(a) * hw, axis=1)
    B = np.fft.rfft(frames(b) * hw, axis=1)
    wk = np.ones(A.shape[0])
    for it in range(iters):
        Sab = (wk[:, None] * A * np.conj(B)).sum(0)
        Sbb = (wk[:, None] * np.abs(B) ** 2).sum(0)
        Sab = ndi.uniform_filter1d(Sab.real, 3) + 1j * ndi.uniform_filter1d(Sab.imag, 3)
        Sbb = ndi.uniform_filter1d(Sbb, 3)
        H = Sab / (Sbb + 1e-6 * Sbb.mean() + 1e-20)
        if it < iters - 1:
            Yp = np.abs(H[None, :] * B) ** 2
            ey = Yp.sum(1)
            ra = (np.abs(A - H[None, :] * B) ** 2).sum(1) / (ey + 1e-12 * (np.abs(A) ** 2).sum() + 1e-20)
            ok = ey > 1e-4 * np.median(ey)
            med = np.median(ra[ok]) if ok.any() else 1.0
            wk = np.where(ok & (ra < max(3 * med, 0.25)), 1.0, 0.0)
            if wk.sum() < 0.5 * len(wk):
                wk = np.ones_like(wk)
    h = np.fft.irfft(H, nfft)
    hh = np.concatenate([h[-int(pre * SR):], h[: int(tail * SR)]])
    k = int(0.05 * SR)
    win = np.ones(len(hh))
    win[-k:] = np.linspace(1, 0, k)
    hh = hh * win
    return signal.fftconvolve(b, hh)[int(pre * SR): int(pre * SR) + n].astype(np.float32)


def _win_sum(v, w):
    if len(v) <= w:
        return np.array([v.sum()])
    c = np.concatenate([[0.0], np.cumsum(v)])
    return c[w:] - c[:-w]


def _window_stats(a, y, n_fft, hop, ws):
    A, Y = _stft(a, n_fft, hop), _stft(y, n_fft, hop)
    fr = np.fft.rfftfreq(n_fft, 1 / SR)
    ok = (fr >= 80) & (fr <= 8000)
    A, Y = A[ok], Y[ok]
    pa, py = (np.abs(A) ** 2).sum(0), (np.abs(Y) ** 2).sum(0)
    xay = (A * np.conj(Y)).real.sum(0)
    w = max(1, int(ws * SR / hop))
    wa, wy, wxy = _win_sum(pa, w), _win_sum(py, w), _win_sum(xay, w)
    g = wxy / (wy + 1e-20)
    e2 = np.maximum(wa - 2 * wxy + wy, 0.0)  # |A-Y|^2 in the window
    act = wy > 1e-2 * wy.max()
    actA = wa > 1e-2 * wa.max()
    out = {}
    rq = np.where(act, e2 / (wy + 1e-20), np.nan)
    gd = np.where(act, 1 - g, np.nan)
    rA = np.where(actA, e2 / (wa + 1e-20), np.nan)
    base = np.nanmedian(rq)
    out["rYd"] = np.nanmax(rq) - base
    out["gd"] = np.nanmax(gd)
    out["gdn"] = np.nanmax(gd) / np.sqrt(base + 1e-3)
    out["rAd"] = np.nanmax(rA) - np.nanmedian(rA)
    return out


def _hole(a, y, n_fft=2048, hop=512, ysil_t=1e-3, aact_t=3e-3, flank_s=0.3, flank_t=1e-2, min_s=0.2, max_s=1.5):
    """Structural 'hole' test: a 0.2-1.5 s stretch where the output is silent although the input is active,
    with output activity right before AND right after it (a note removed from inside a phrase).  Returns the share
    of the clip's input energy inside the largest such hole.  A rest at the clip edge, or a long silent
    section (damage/bleed), is not a hole."""
    A, Y = _stft(a, n_fft, hop), _stft(y, n_fft, hop)
    fr = np.fft.rfftfreq(n_fft, 1 / SR)
    ok = (fr >= 80) & (fr <= 8000)
    ea, ey = (np.abs(A[ok]) ** 2).sum(0), (np.abs(Y[ok]) ** 2).sum(0)
    sea, sey = ndi.uniform_filter1d(ea, 5), ndi.uniform_filter1d(ey, 5)
    refA, refY = np.percentile(sea, 75) + 1e-30, np.percentile(sey, 75) + 1e-30
    ex = (sey < ysil_t * refY) & (sea > aact_t * refA)
    lab, n = ndi.label(ex)
    w = int(flank_s * SR / hop) + 1
    best, tot = 0.0, ea.sum() + 1e-30
    for i in range(1, n + 1):
        idx = np.flatnonzero(lab == i)
        s0, e0 = idx[0], idx[-1]
        L = (e0 - s0 + 1) * hop / SR
        if not (min_s <= L <= max_s):
            continue
        left = s0 - w >= 0 and (sey[s0 - w:s0] > flank_t * refY).any()
        right = e0 + w < len(sey) and (sey[e0 + 1:e0 + 1 + w] > flank_t * refY).any()
        if left and right:
            best = max(best, ea[s0:e0 + 1].sum() / tot)
    return best


def _tex(a, y, n_fft=4096, hop=512, kappa=10.0, ws=0.5):
    """Target-excess at fine frequency resolution: share of the predicted output energy sitting in cells where the
    input has >10 dB less energy (added or re-pitched partials; damage never removes energy from a cell)."""
    A, Y = _stft(a, n_fft, hop), _stft(y, n_fft, hop)
    fr = np.fft.rfftfreq(n_fft, 1 / SR)
    ok = (fr >= 80) & (fr <= 8000)
    pa, py = np.abs(A[ok]) ** 2, np.abs(Y[ok]) ** 2
    ex = np.maximum(py - kappa * pa, 0.0)
    w = max(1, int(ws * SR / hop))
    ne, dn = _win_sum(ex.sum(0), w), _win_sum(py.sum(0), w)
    act = dn > 1e-2 * dn.max()
    r = np.where(act, ne / (dn + 1e-20), np.nan)
    return float(np.nanmax(r) / (np.nanmedian(r) + 2e-3))  # worst window relative to the clip's own typical level


@dataclass
class NoteScores:
    """Raw evidence values for one (input, output) pair. ``lag_ms`` is the absolute global shift in ms."""
    lag_ms: float
    rAd: float
    rYd: float
    gd: float
    gdn: float
    hole: float
    tex: float

    def scaled(self, thr: dict) -> dict:
        raw = {"lag": self.lag_ms, **{k: getattr(self, k) for k in FEATURES[1:]}}
        return {k: raw[k] / thr["scales"][k] for k in FEATURES}

    def score(self, thr: dict) -> float:
        """One number; above ``thr['score']`` = notes or timing probably changed."""
        return float(max(self.scaled(thr).values()))

    def flags(self, thr: dict) -> list[str]:
        out: list[str] = []
        for k, v in self.scaled(thr).items():
            if v > thr["score"] and FLAG_NAME[k] not in out:
                out.append(FLAG_NAME[k])
        return out


def compare(inp: np.ndarray, out: np.ndarray, sr: int) -> NoteScores:
    """``inp`` = the recording that was restored, ``out`` = the restored audio (or a clean reference)."""
    a = np.asarray(inp, np.float32)
    b = np.asarray(out, np.float32)
    if sr != SR:
        g = int(np.gcd(int(sr), SR))
        a, b = signal.resample_poly(a, SR // g, int(sr) // g), signal.resample_poly(b, SR // g, int(sr) // g)
    n = min(len(a), len(b))
    a, b = a[:n].astype(np.float64), b[:n].astype(np.float64)
    if n < SR // 4 or a.std() < 1e-8 or b.std() < 1e-8:  # silent or too short to judge
        return NoteScores(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    lag = _gcc_lag(a, b)
    sh = int(round(lag / 1000 * SR))
    y = _wiener(a, np.roll(b, sh) if sh else b)
    s = _window_stats(a, y, 1024, 256, 0.5)
    l = _window_stats(a, y, 2048, 512, 0.5)
    q = _window_stats(a, y, 1024, 256, 0.25)
    return NoteScores(abs(lag), s["rAd"], l["rYd"], l["gd"], q["gdn"], _hole(a, y), _tex(a, y))

