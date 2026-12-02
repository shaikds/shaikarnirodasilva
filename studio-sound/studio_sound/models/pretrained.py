"""Load a BS-RoFormer separator checkpoint (e.g. BS-RoFormer-SW) as the cleaner's backbone.

Keeps band_split + transformer layers + final_norm; drops the mask estimators; the new
direct head and band-energy input stay zero-initialised, so the loaded model starts as
the identity.

The architecture is read off the weight shapes (dim, depth, heads, band widths, stereo
or mono). STFT settings are not in the weights: they come from a YAML next to the
checkpoint (ZFTurbo-style ``model: {stft_n_fft, stft_hop_length, stft_win_length}``) or
from the defaults below, with a warning.

UNTESTED against the real BS-RoFormer-SW file (not downloadable from the cloud session):
``python -m studio_sound.models.pretrained PATH`` prints what it infers; run it first.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import torch
import yaml

from studio_sound.models.bs_roformer import BSRoFormerCleaner, RoFormerConfig

DEFAULT_STFT = {"n_fft": 2048, "hop_length": 441, "win_length": 2048}
BACKBONE_PREFIXES = ("band_split.", "layers.", "final_norm.")
CKPT_EXT = (".ckpt", ".pth", ".pt", ".safetensors", ".bin")


def find_checkpoint(path: Path) -> Path:
    path = Path(path)
    if path.is_file():
        return path
    files = sorted(p for p in path.rglob("*") if p.suffix in CKPT_EXT)
    if not files:
        raise FileNotFoundError(f"no checkpoint ({', '.join(CKPT_EXT)}) under {path}")
    return files[0]


def load_state_dict(path: Path) -> dict:
    path = find_checkpoint(path)
    if path.suffix == ".safetensors":
        from safetensors.torch import load_file
        sd = load_file(str(path))
    else:
        try:
            sd = torch.load(path, map_location="cpu", weights_only=True)  # no arbitrary code from pickles
        except Exception as e:
            raise RuntimeError(f"{path}: not loadable with weights_only=True ({e}). Inspect the file before "
                               "trusting it with weights_only=False.") from e
    for key in ("state_dict", "model", "model_state_dict"):
        if isinstance(sd, dict) and key in sd and isinstance(sd[key], dict):
            sd = sd[key]
    out = {}
    for k, v in sd.items():
        if not torch.is_tensor(v):
            continue
        for pre in ("module.", "model."):
            if k.startswith(pre):
                k = k[len(pre):]
        out[k] = v
    return out


def read_stft_yaml(path: Path) -> dict | None:
    base = Path(path)
    folder = base if base.is_dir() else base.parent
    for y in sorted(folder.glob("*.yaml")) + sorted(folder.glob("*.yml")):
        try:
            data = yaml.safe_load(y.read_text()) or {}
        except yaml.YAMLError:
            continue
        m = data.get("model", data)
        if isinstance(m, dict) and "stft_n_fft" in m:
            return {"n_fft": m["stft_n_fft"], "hop_length": m.get("stft_hop_length", 512),
                    "win_length": m.get("stft_win_length", m["stft_n_fft"]),
                    "_source": str(y)}
    return None


def infer_config(sd: dict) -> dict:
    """Architecture from weight shapes."""
    feats = sorted({int(m.group(1)) for k in sd if (m := re.match(r"band_split\.to_features\.(\d+)\.1\.weight", k))})
    if not feats:
        raise ValueError("no band_split.to_features.*.1.weight: not a BS-RoFormer checkpoint")
    dims_in = [sd[f"band_split.to_features.{i}.1.weight"].shape[1] for i in feats]
    dim = sd["band_split.to_features.0.1.weight"].shape[0]
    channels, bands = None, None
    for c in (2, 1):
        if all(d % (2 * c) == 0 for d in dims_in):
            b = [d // (2 * c) for d in dims_in]
            if (sum(b) - 1) & (sum(b) - 2) == 0:  # sum = 2^k + 1 bins
                channels, bands = c, b
                break
    if channels is None:
        raise ValueError(f"can't infer channels/bands from input dims {dims_in[:5]}…")
    depth = max(int(m.group(1)) for k in sd if (m := re.match(r"layers\.(\d+)\.", k))) + 1
    if any(k.startswith("layers.0.2.") for k in sd):
        raise ValueError("checkpoint has a linear transformer per layer (linear_transformer_depth>0): unsupported")

    def tdepth(which):
        return len({m.group(1) for k in sd if (m := re.match(rf"layers\.0\.{which}\.layers\.(\d+)\.", k))})

    qkv = sd["layers.0.0.layers.0.0.to_qkv.weight"].shape[0]
    gates = sd.get("layers.0.0.layers.0.0.to_gates.weight")
    heads = gates.shape[0] if gates is not None else 8
    return {
        "dim": dim, "depth": depth, "time_transformer_depth": tdepth(0), "freq_transformer_depth": tdepth(1),
        "heads": heads, "dim_head": qkv // 3 // heads, "gated_attention": gates is not None,
        "ff_mult": sd["layers.0.0.layers.0.1.net.1.weight"].shape[0] // dim,
        "audio_channels": channels, "freqs_per_bands": bands, "n_fft": 2 * (sum(bands) - 1),
        "_heads_guessed": gates is None,
    }


ARCH_KEYS = {"dim", "depth", "time_transformer_depth", "freq_transformer_depth", "heads", "dim_head",
             "gated_attention", "ff_mult", "audio_channels", "freqs_per_bands", "n_fft", "hop_length", "win_length"}


def build_for_config(model_cfg: dict) -> tuple[BSRoFormerCleaner, dict]:
    """Model for ``model.pretrained``: architecture from the checkpoint, everything else
    (band_energy, head size, dropout, ...) from ``model.params``."""
    extra = {k: v for k, v in (model_cfg.get("params") or {}).items() if k not in ARCH_KEYS}
    return build_from_checkpoint(model_cfg["pretrained"], **extra)


def build_from_checkpoint(path: Path, **overrides) -> tuple[BSRoFormerCleaner, dict]:
    sd = load_state_dict(path)
    arch = infer_config(sd)
    stft = read_stft_yaml(path) or {**DEFAULT_STFT, "n_fft": arch["n_fft"], "win_length": arch["n_fft"],
                                    "_source": "defaults (no YAML found: CHECK the checkpoint's hop length)"}
    params = {k: v for k, v in arch.items() if not k.startswith("_")}
    params.update(n_fft=stft["n_fft"], hop_length=stft["hop_length"], win_length=stft["win_length"])
    params.update(overrides)
    model = BSRoFormerCleaner(RoFormerConfig.from_dict(params))
    report = load_backbone(model, sd)
    report.update(arch=arch, stft=stft)
    return model, report


def load_backbone(model: BSRoFormerCleaner, src) -> dict:
    """Copy backbone weights from a checkpoint (path or state dict). Strict on the backbone."""
    sd = load_state_dict(src) if not isinstance(src, dict) else src
    own = model.state_dict()
    loaded, mismatched, missing = [], [], []
    for k, v in own.items():
        if not k.startswith(BACKBONE_PREFIXES):
            continue
        if k not in sd:
            missing.append(k)
        elif sd[k].shape != v.shape:
            mismatched.append(f"{k}: ckpt {tuple(sd[k].shape)} vs model {tuple(v.shape)}")
        else:
            own[k] = sd[k].to(v.dtype)
            loaded.append(k)
    if missing or mismatched:
        raise ValueError(f"backbone mismatch: {len(missing)} missing (e.g. {missing[:3]}), "
                         f"{len(mismatched)} shape mismatches (e.g. {mismatched[:3]})")
    model.load_state_dict(own)
    skipped = sorted({k.split(".")[0] for k in sd if not k.startswith(BACKBONE_PREFIXES)})
    ignored = [k for k in sd if k.startswith(BACKBONE_PREFIXES) and k not in own]
    return {"loaded_tensors": len(loaded), "skipped_top_level": skipped, "ignored_backbone_keys": ignored[:10],
            "n_ignored_backbone_keys": len(ignored)}


def main(argv=None) -> int:
    path = Path((argv or sys.argv[1:])[0])
    model, rep = build_from_checkpoint(path)
    rep["params_M"] = round(sum(p.numel() for p in model.parameters()) / 1e6, 2)
    print(json.dumps(rep, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
