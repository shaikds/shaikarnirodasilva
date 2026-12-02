"""Run a trained cleaner on audio files, whole clip at a time or in overlap-add chunks.

    python -m studio_sound.infer --ckpt outputs/X/ckpt_best.pt --in DIR_OR_FILE --out DIR

Long clips are cut into ``--chunk`` second pieces with ``--overlap`` (fraction) and
recombined with complementary Hann cross-fades (no seams).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
import torch

from studio_sound.models.bs_roformer import build_model
from studio_sound.sim.dsp import resample
from studio_sound.utils import get_device

AUDIO_EXT = {".wav", ".flac", ".mp3", ".ogg", ".m4a"}


def load_checkpoint(path: Path, device):
    state = torch.load(path, map_location="cpu", weights_only=False)
    cfg = state["cfg"]
    model = build_model(cfg["model"], cfg["stft"])
    model.load_state_dict(state["model"])
    return model.to(device).eval(), cfg


@torch.no_grad()
def restore(model, x: np.ndarray, sr: int, chunk_s: float, overlap: float, device, batch: int = 4) -> np.ndarray:
    n = len(x)
    size = int(chunk_s * sr)
    if n <= size:
        return model(torch.from_numpy(x[None]).to(device)).float().cpu().numpy()[0]
    hop = max(1, int(size * (1 - overlap)))
    starts = list(range(0, n - size, hop)) + [n - size]
    fade = int(size - hop)
    win = np.ones(size, np.float64)
    if fade > 0:  # complementary cross-fades: sin² ramps sum to 1
        ramp = np.sin(np.linspace(0, np.pi / 2, fade)) ** 2
        win[:fade], win[-fade:] = ramp, ramp[::-1]
    out, norm = np.zeros(n), np.zeros(n)
    for i in range(0, len(starts), batch):
        ss = starts[i:i + batch]
        xb = torch.from_numpy(np.stack([x[s:s + size] for s in ss])).to(device)
        yb = model(xb).float().cpu().numpy()
        for s, y in zip(ss, yb):
            w = win.copy()
            if s == 0:
                w[:fade] = 1.0
            if s == n - size:
                w[-fade:] = 1.0
            out[s:s + size] += y * w
            norm[s:s + size] += w
    return (out / np.maximum(norm, 1e-8)).astype(np.float32)


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--ckpt", type=Path, required=True)
    p.add_argument("--in", dest="inp", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--chunk", type=float, default=None, help="seconds (default: the training segment)")
    p.add_argument("--overlap", type=float, default=0.25)
    p.add_argument("--out-sr", type=int, default=None, help="resample output (the app uses 48000)")
    args = p.parse_args(argv)
    device = get_device()
    model, cfg = load_checkpoint(args.ckpt, device)
    sr = cfg["audio"]["sample_rate"]
    chunk = args.chunk or cfg["audio"]["segment_seconds"]
    files = [args.inp] if args.inp.is_file() else sorted(p for p in args.inp.rglob("*") if p.suffix.lower() in AUDIO_EXT)
    args.out.mkdir(parents=True, exist_ok=True)
    for f in files:
        x, fsr = sf.read(str(f), dtype="float32", always_2d=True)
        x = resample(x.mean(1), fsr, sr)
        y = restore(model, x, sr, chunk, args.overlap, device)
        osr = args.out_sr or sr
        sf.write(args.out / (f.stem.replace("_degraded", "") + "_pred.wav"), resample(y, sr, osr), osr, subtype="PCM_24")
    print(f"restored {len(files)} file(s) → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
