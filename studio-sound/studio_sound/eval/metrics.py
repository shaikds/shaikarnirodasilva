"""Reference-based metrics (NumPy/SciPy only; no downloads).

Higher is better: multi_mel_snr, fwssnr, si_sdr.  Lower is better: lsd, mrs, l1_sd.
Identical inputs give the best value (SNR-type metrics are capped at SNR_CAP).

Definitions (documented so numbers can be compared with papers):
- multi_mel_snr: mean over 3 STFT resolutions (512/1024/2048, hop 1/4, 80/128/128 mel
  bands) of 10·log10(‖M_ref‖² / ‖M_ref − M_pred‖²) on mel magnitudes (MSR Challenge style).
- lsd: log-spectral distance, mean over frames of sqrt(mean over bins (10·log10 P_ref − 10·log10 P_pred)²), dB.
- fwssnr: frequency-weighted segmental SNR (Hu & Loizou 2008 / pysepm): 30 ms Hann frames,
  25 Gaussian critical-band filters, weight = band energy^0.2, per-band SNR clipped to [−10, 35] dB.
- mrs: multi-resolution STFT distance = mean over resolutions of spectral convergence + mean |log S_ref − log S_pred|.
- l1_sd: L1 distance between log10 power spectrograms (n_fft 2048), mean over bins and frames.
- si_sdr: scale-invariant SDR (secondary only: it punishes tiny timing/phase shifts).
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from scipy import signal

SNR_CAP = 100.0
EPS = 1e-10


def _align_len(a, b):
    n = min(len(a), len(b))
    return np.asarray(a[:n], np.float64), np.asarray(b[:n], np.float64)


def _stft_mag(x, n_fft, hop):
    _, _, z = signal.stft(x, nperseg=n_fft, noverlap=n_fft - hop, window="hann", boundary=None, padded=True)
    return np.abs(z)


@lru_cache(maxsize=16)
def mel_filterbank(sr: int, n_fft: int, n_mels: int, fmin: float = 0.0, fmax: float | None = None) -> np.ndarray:
    """Slaney-style triangular mel filters, shape (n_mels, n_fft//2+1)."""
    fmax = fmax or sr / 2
    hz2mel = lambda f: 2595.0 * np.log10(1.0 + f / 700.0)  # noqa: E731
    mel2hz = lambda m: 700.0 * (10 ** (m / 2595.0) - 1.0)  # noqa: E731
    pts = mel2hz(np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2))
    freqs = np.linspace(0, sr / 2, n_fft // 2 + 1)
    fb = np.zeros((n_mels, len(freqs)))
    for i in range(n_mels):
        lo, c, hi = pts[i], pts[i + 1], pts[i + 2]
        fb[i] = np.clip(np.minimum((freqs - lo) / (c - lo + EPS), (hi - freqs) / (hi - c + EPS)), 0, None)
        fb[i] *= 2.0 / (hi - lo + EPS)
    return fb


def _snr(ref_energy, err_energy):
    if err_energy <= ref_energy * 10 ** (-SNR_CAP / 10):
        return SNR_CAP
    return float(10 * np.log10((ref_energy + EPS) / (err_energy + EPS)))


def multi_mel_snr(pred, ref, sr, resolutions=((512, 80), (1024, 128), (2048, 128))) -> float:
    pred, ref = _align_len(pred, ref)
    vals = []
    for n_fft, n_mels in resolutions:
        fb = mel_filterbank(sr, n_fft, n_mels)
        mr, mp = fb @ _stft_mag(ref, n_fft, n_fft // 4), fb @ _stft_mag(pred, n_fft, n_fft // 4)
        vals.append(_snr(np.sum(mr**2), np.sum((mr - mp) ** 2)))
    return float(np.mean(vals))


def lsd(pred, ref, sr=None, n_fft=2048) -> float:
    pred, ref = _align_len(pred, ref)
    pr, pp = _stft_mag(ref, n_fft, n_fft // 4) ** 2, _stft_mag(pred, n_fft, n_fft // 4) ** 2
    d = 10 * np.log10(pr + EPS) - 10 * np.log10(pp + EPS)
    return float(np.mean(np.sqrt(np.mean(d**2, axis=0))))


_CENT = [50, 120, 190, 260, 330, 400, 470, 540, 617.372, 703.378, 798.717, 904.128, 1020.38, 1148.30,
         1288.72, 1442.54, 1610.70, 1794.16, 1993.93, 2211.08, 2446.71, 2701.97, 2978.04, 3276.17, 3597.63]
_BW = [70, 70, 70, 70, 70, 70, 70, 77.3724, 86.0056, 95.3398, 105.411, 116.256, 127.914, 140.423, 153.823,
       168.154, 183.457, 199.776, 217.153, 235.631, 255.255, 276.072, 298.126, 321.465, 346.136]


def fwssnr(pred, ref, sr, frame_s=0.03, gamma=0.2, lo=-10.0, hi=35.0) -> float:
    pred, ref = _align_len(pred, ref)
    win = int(round(frame_s * sr))
    hop = win // 4
    n_fft = 2 ** math.ceil(math.log2(2 * win))
    half = n_fft // 2
    j = np.arange(half)
    bw_min, min_factor = _BW[0], math.exp(-30.0 / (2.0 * 2.303))
    filt = np.zeros((len(_CENT), half))
    for i, (cf, bw) in enumerate(zip(_CENT, _BW)):
        f0, b = cf / (sr / 2) * half, bw / (sr / 2) * half
        row = np.exp(-11 * ((j - math.floor(f0)) / b) ** 2 + (math.log(bw_min) - math.log(bw)))
        filt[i] = row * (row > min_factor)
    window = 0.5 * (1 - np.cos(2 * np.pi * np.arange(1, win + 1) / (win + 1)))
    vals = []
    for start in range(0, len(ref) - win + 1, hop):
        cs = np.abs(np.fft.fft(ref[start:start + win] * window, n_fft))[:half]
        ps = np.abs(np.fft.fft(pred[start:start + win] * window, n_fft))[:half]
        cs, ps = cs / (cs.sum() + EPS), ps / (ps.sum() + EPS)
        ce, pe = filt @ cs, filt @ ps
        err = (ce - pe) ** 2
        with np.errstate(divide="ignore"):
            snr = np.where(err > 0, 10 * np.log10(ce**2 / np.maximum(err, 1e-300) + 1e-300), hi)
        snr = np.clip(snr, lo, hi)
        w = ce**gamma
        if np.sum(w) > 0:  # all-silent reference frames have nothing to score
            vals.append(np.sum(w * snr) / np.sum(w))
    return float(np.mean(vals)) if vals else float("nan")


def mrs(pred, ref, sr=None, resolutions=(512, 1024, 2048)) -> float:
    pred, ref = _align_len(pred, ref)
    out = []
    for n in resolutions:
        sr_, sp = _stft_mag(ref, n, n // 4), _stft_mag(pred, n, n // 4)
        sc = np.linalg.norm(sr_ - sp) / (np.linalg.norm(sr_) + EPS)
        mag = np.mean(np.abs(np.log(sr_ + 1e-7) - np.log(sp + 1e-7)))
        out.append(sc + mag)
    return float(np.mean(out))


def l1_sd(pred, ref, sr=None, n_fft=2048) -> float:
    pred, ref = _align_len(pred, ref)
    pr, pp = _stft_mag(ref, n_fft, n_fft // 4) ** 2, _stft_mag(pred, n_fft, n_fft // 4) ** 2
    return float(np.mean(np.abs(np.log10(pr + EPS) - np.log10(pp + EPS))))


def si_sdr(pred, ref, sr=None) -> float:
    pred, ref = _align_len(pred, ref)
    pred, ref = pred - pred.mean(), ref - ref.mean()
    a = np.dot(pred, ref) / (np.dot(ref, ref) + EPS)
    t = a * ref
    return _snr(np.sum(t**2), np.sum((pred - t) ** 2))


REFERENCE_METRICS = {
    "multi_mel_snr": (multi_mel_snr, "higher"),
    "fwssnr": (fwssnr, "higher"),
    "lsd": (lsd, "lower"),
    "mrs": (mrs, "lower"),
    "l1_sd": (l1_sd, "lower"),
    "si_sdr": (si_sdr, "higher"),
}
