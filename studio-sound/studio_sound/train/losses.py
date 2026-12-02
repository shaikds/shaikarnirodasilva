"""Training losses: L1 waveform + multi-resolution STFT (spectral convergence + log magnitude)."""

from __future__ import annotations

import torch
import torch.nn.functional as F
from torch import nn


class MultiResolutionSTFTLoss(nn.Module):
    """``log_eps`` floors the log magnitude. Too small (1e-7) and digital silence in the
    target (common in stems) makes the loss chase noise ~140 dB down, swamping everything
    else; 1e-4 sits ~100 dB under a -20 dBFS signal's STFT peaks."""

    def __init__(self, resolutions=((512, 128, 512), (1024, 256, 1024), (2048, 512, 2048)), log_eps=1e-4):
        super().__init__()
        self.resolutions, self.log_eps = resolutions, log_eps
        for i, (_, _, win) in enumerate(resolutions):
            self.register_buffer(f"win{i}", torch.hann_window(win), persistent=False)

    def forward(self, pred, target):
        loss = 0.0
        for i, (n_fft, hop, win) in enumerate(self.resolutions):
            w = getattr(self, f"win{i}")
            p = torch.stft(pred.float(), n_fft, hop, win, w, return_complex=True).abs()
            t = torch.stft(target.float(), n_fft, hop, win, w, return_complex=True).abs()
            sc = torch.linalg.norm(t - p, dim=(-2, -1)) / (torch.linalg.norm(t, dim=(-2, -1)) + 1e-7)
            mag = F.l1_loss(torch.log(p + self.log_eps), torch.log(t + self.log_eps))
            loss = loss + sc.mean() + mag
        return loss / len(self.resolutions)


class RestorationLoss(nn.Module):
    def __init__(self, l1_weight=1.0, stft_weight=1.0, resolutions=None, log_eps=1e-4):
        super().__init__()
        self.l1_weight, self.stft_weight = l1_weight, stft_weight
        kw = {"log_eps": log_eps} | ({"resolutions": tuple(map(tuple, resolutions))} if resolutions else {})
        self.mrstft = MultiResolutionSTFTLoss(**kw)

    def forward(self, pred, target):
        l1 = F.l1_loss(pred.float(), target.float())
        st = self.mrstft(pred, target)
        total = self.l1_weight * l1 + self.stft_weight * st
        return total, {"l1": float(l1.detach()), "mrstft": float(st.detach())}
