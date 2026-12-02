"""Band-split RoFormer cleaner with a direct-mapping head.

Backbone follows lucidrains/BS-RoFormer (band split → alternating time/frequency
transformers with rotary attention → final norm) and keeps its parameter names, so a
BS-RoFormer separator checkpoint loads into it (``studio_sound/models/pretrained.py``).

Changes for restoration (CLAUDE.md):
- No mask heads. ``DirectHead`` predicts a complex correction per band; the clean
  spectrum is ``X + head(features)``. Its last layer is zero-initialised, so a fresh
  (or freshly loaded) model is the identity: output = input.
- ``band_energy``: the per-band log-RMS of the input is fed next to the RMS-normalised
  band, so absolute band levels survive the normalisation (zero-init too).
- Mono in/out. With ``audio_channels=2`` a mono input is duplicated (dual mono) to reuse
  a stereo checkpoint's input layer; the two output channels are averaged.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field

import torch
import torch.nn.functional as F
from torch import nn
from torch.utils.checkpoint import checkpoint

# lucidrains DEFAULT_FREQS_PER_BANDS (n_fft 2048 → 1025 bins)
DEFAULT_BANDS_1025 = (2,) * 24 + (4,) * 12 + (12,) * 8 + (24,) * 8 + (48,) * 8 + (128, 129)


def bands_for(n_bins: int) -> tuple[int, ...]:
    """Band widths for any bin count: the default layout's edges rescaled, duplicates merged."""
    if n_bins == 1025:
        return DEFAULT_BANDS_1025
    edges, acc = [0], 0
    for w in DEFAULT_BANDS_1025:
        acc += w
        edges.append(acc)
    scaled = sorted({round(e * (n_bins - 1) / 1024) for e in edges})
    scaled[-1] = n_bins
    widths = tuple(b - a for a, b in zip(scaled, scaled[1:]) if b > a)
    assert sum(widths) == n_bins
    return widths


@dataclass
class RoFormerConfig:
    dim: int = 128
    depth: int = 4
    time_transformer_depth: int = 1
    freq_transformer_depth: int = 1
    heads: int = 4
    dim_head: int = 32
    ff_mult: int = 4
    attn_dropout: float = 0.0
    ff_dropout: float = 0.0
    gated_attention: bool = True        # lucidrains `to_gates`
    n_fft: int = 512
    hop_length: int = 128
    win_length: int = 512
    audio_channels: int = 1
    freqs_per_bands: tuple[int, ...] | None = None   # None: bands_for(n_fft // 2 + 1)
    band_energy: bool = True
    head_hidden_mult: int = 4
    grad_checkpointing: bool = False

    def bands(self) -> tuple[int, ...]:
        return tuple(self.freqs_per_bands) if self.freqs_per_bands else bands_for(self.n_fft // 2 + 1)

    @classmethod
    def from_dict(cls, d: dict) -> "RoFormerConfig":
        names = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in names})


class RMSNorm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.scale = dim**0.5
        self.gamma = nn.Parameter(torch.ones(dim))

    def forward(self, x):
        return F.normalize(x, dim=-1) * self.scale * self.gamma


class RotaryEmbedding(nn.Module):
    """Interleaved rotary embedding (rotary-embedding-torch convention), no parameters."""

    def __init__(self, dim, theta=10000.0):
        super().__init__()
        self.register_buffer("inv_freq", 1.0 / theta ** (torch.arange(0, dim, 2).float() / dim), persistent=False)

    def forward(self, x):  # x: (..., n, d)
        n = x.shape[-2]
        t = torch.arange(n, device=x.device, dtype=self.inv_freq.dtype)
        freqs = torch.einsum("n,f->nf", t, self.inv_freq).repeat_interleave(2, dim=-1)
        cos, sin = freqs.cos().to(x.dtype), freqs.sin().to(x.dtype)
        x1, x2 = x[..., 0::2], x[..., 1::2]
        rot = torch.stack((-x2, x1), dim=-1).flatten(-2)
        return x * cos + rot * sin


class FeedForward(nn.Module):
    def __init__(self, dim, mult=4, dropout=0.0):
        super().__init__()
        inner = int(dim * mult)
        self.net = nn.Sequential(RMSNorm(dim), nn.Linear(dim, inner), nn.GELU(), nn.Dropout(dropout),
                                 nn.Linear(inner, dim), nn.Dropout(dropout))

    def forward(self, x):
        return self.net(x)


class Attention(nn.Module):
    def __init__(self, dim, heads, dim_head, dropout=0.0, rotary=None, gated=True):
        super().__init__()
        self.heads, self.dropout = heads, dropout
        inner = heads * dim_head
        self.rotary_embed = rotary
        self.norm = RMSNorm(dim)
        self.to_qkv = nn.Linear(dim, inner * 3, bias=False)
        self.to_gates = nn.Linear(dim, heads) if gated else None
        self.to_out = nn.Sequential(nn.Linear(inner, dim, bias=False), nn.Dropout(dropout))

    def forward(self, x):
        b, n, _ = x.shape
        x = self.norm(x)
        q, k, v = self.to_qkv(x).view(b, n, 3, self.heads, -1).permute(2, 0, 3, 1, 4)
        if self.rotary_embed is not None:
            q, k = self.rotary_embed(q), self.rotary_embed(k)
        out = F.scaled_dot_product_attention(q, k, v, dropout_p=self.dropout if self.training else 0.0)
        if self.to_gates is not None:
            out = out * self.to_gates(x).sigmoid().permute(0, 2, 1).unsqueeze(-1)
        return self.to_out(out.permute(0, 2, 1, 3).reshape(b, n, -1))


class Transformer(nn.Module):
    def __init__(self, cfg: RoFormerConfig, depth: int, rotary):
        super().__init__()
        self.layers = nn.ModuleList([
            nn.ModuleList([Attention(cfg.dim, cfg.heads, cfg.dim_head, cfg.attn_dropout, rotary,
                                     cfg.gated_attention),
                           FeedForward(cfg.dim, cfg.ff_mult, cfg.ff_dropout)])
            for _ in range(depth)])

    def forward(self, x):
        for attn, ff in self.layers:
            x = attn(x) + x
            x = ff(x) + x
        return x


class BandSplit(nn.Module):
    def __init__(self, dim, dims_in):
        super().__init__()
        self.dims_in = dims_in
        self.to_features = nn.ModuleList([nn.Sequential(RMSNorm(d), nn.Linear(d, dim)) for d in dims_in])

    def forward(self, x):  # (b, t, sum(dims_in)) → (b, t, bands, dim)
        parts = x.split(self.dims_in, dim=-1)
        return torch.stack([f(p) for f, p in zip(self.to_features, parts)], dim=-2)


class DirectHead(nn.Module):
    """Per band: dim → hidden → complex correction (2·freqs·channels). Last layer zero-init."""

    def __init__(self, dim, dims_out, hidden_mult=4):
        super().__init__()
        self.dims_out = dims_out
        self.to_freqs = nn.ModuleList()
        for d in dims_out:
            last = nn.Linear(dim * hidden_mult, d)
            nn.init.zeros_(last.weight)
            nn.init.zeros_(last.bias)
            self.to_freqs.append(nn.Sequential(nn.Linear(dim, dim * hidden_mult), nn.GELU(), last))

    def forward(self, x):  # (b, t, bands, dim) → (b, t, sum(dims_out))
        return torch.cat([f(x[..., i, :]) for i, f in enumerate(self.to_freqs)], dim=-1)


class BSRoFormerCleaner(nn.Module):
    def __init__(self, cfg: RoFormerConfig):
        super().__init__()
        self.cfg = cfg
        bands = cfg.bands()
        assert sum(bands) == cfg.n_fft // 2 + 1, (sum(bands), cfg.n_fft)
        dims = [2 * f * cfg.audio_channels for f in bands]
        self.band_split = BandSplit(cfg.dim, dims)
        if cfg.band_energy:
            self.band_energy = nn.ModuleList([nn.Linear(cfg.audio_channels, cfg.dim) for _ in bands])
            for lin in self.band_energy:
                nn.init.zeros_(lin.weight)
                nn.init.zeros_(lin.bias)
        time_rot, freq_rot = RotaryEmbedding(cfg.dim_head), RotaryEmbedding(cfg.dim_head)
        self.layers = nn.ModuleList([
            nn.ModuleList([Transformer(cfg, cfg.time_transformer_depth, time_rot),
                           Transformer(cfg, cfg.freq_transformer_depth, freq_rot)])
            for _ in range(cfg.depth)])
        self.final_norm = RMSNorm(cfg.dim)
        self.head = DirectHead(cfg.dim, dims, cfg.head_hidden_mult)
        self.register_buffer("window", torch.hann_window(cfg.win_length), persistent=False)

    # -------------------------------------------------------------- STFT

    def stft(self, wav):  # (b, c, n) → (b, c, F, T) complex
        b, c, n = wav.shape
        z = torch.stft(wav.reshape(b * c, n).float(), self.cfg.n_fft, self.cfg.hop_length, self.cfg.win_length,
                       self.window, return_complex=True)
        return z.view(b, c, *z.shape[-2:])

    def istft(self, z, length):
        b, c = z.shape[:2]
        y = torch.istft(z.reshape(b * c, *z.shape[-2:]), self.cfg.n_fft, self.cfg.hop_length, self.cfg.win_length,
                        self.window, length=length)
        return y.view(b, c, -1)

    # -------------------------------------------------------------- forward

    def forward(self, wav: torch.Tensor) -> torch.Tensor:
        """wav: (b, n) or (b, 1, n) mono → (b, n) restored."""
        if wav.dim() == 2:
            wav = wav.unsqueeze(1)
        n = wav.shape[-1]
        c = self.cfg.audio_channels
        if wav.shape[1] != c:
            wav = wav.mean(1, keepdim=True).expand(-1, c, -1)
        spec = self.stft(wav)                                   # (b, c, F, T)
        b, _, nf, t = spec.shape
        x = torch.view_as_real(spec).permute(0, 3, 2, 1, 4)     # (b, T, F, c, 2)  [freq-major, like lucidrains]
        x = x.reshape(b, t, nf * c * 2)
        feats = self.band_split(x)                              # (b, T, bands, dim)
        if self.cfg.band_energy:
            feats = feats + self._energy_features(x)
        for time_tf, freq_tf in self.layers:
            feats = self._run(time_tf, feats.transpose(1, 2))   # (b, bands, T, d): attend over time
            feats = self._run(freq_tf, feats.transpose(1, 2))   # (b, T, bands, d): attend over bands
        feats = self.final_norm(feats)
        delta = self.head(feats).float()                        # (b, T, F*c*2)
        y = x.float() + delta                                   # identity at init
        y = torch.view_as_complex(y.view(b, t, nf, c, 2).permute(0, 3, 2, 1, 4).contiguous())
        out = self.istft(y, n)                                  # (b, c, n)
        return out.mean(1)

    def _energy_features(self, x):
        parts = x.split(self.band_split.dims_in, dim=-1)
        c = self.cfg.audio_channels
        feats = []
        for lin, p in zip(self.band_energy, parts):
            q = p.reshape(*p.shape[:-1], -1, c, 2)              # (b, T, f, c, 2)
            e = torch.log(q.float().pow(2).sum(-1).mean(-2).add(1e-8).sqrt())  # (b, T, c) log-RMS per channel
            feats.append(lin(e.to(lin.weight.dtype)))
        return torch.stack(feats, dim=-2)

    def _run(self, tf, x):
        b, a, s, d = x.shape
        y = x.reshape(b * a, s, d)
        if self.cfg.grad_checkpointing and self.training:
            y = checkpoint(tf, y, use_reentrant=False)
        else:
            y = tf(y)
        return y.view(b, a, s, d)


def build_model(model_cfg: dict, stft_cfg: dict | None = None) -> BSRoFormerCleaner:
    d = dict(model_cfg.get("params", {}))
    if stft_cfg:
        d.update(n_fft=stft_cfg["n_fft"], hop_length=stft_cfg["hop_length"], win_length=stft_cfg["win_length"])
    return BSRoFormerCleaner(RoFormerConfig.from_dict(d))


def config_dict(cfg: RoFormerConfig) -> dict:
    d = asdict(cfg)
    d["freqs_per_bands"] = list(cfg.bands())
    return d
