"""Run a trained cleaner on audio files with Lightning's ``Trainer.predict``.

    python -m studio_sound.infer --ckpt outputs/X/ckpt_best.ckpt --in DIR_OR_FILE --out DIR
    python -m studio_sound.infer ... --devices 4          # split the files over 4 GPUs

Each file is restored whole, or in ``--chunk`` second pieces with ``--overlap`` (fraction)
recombined with complementary sin² cross-fades (no seams). Output: ``<stem>_pred.wav``,
24-bit, at the model rate or ``--out-sr``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import lightning as L
import numpy as np
import soundfile as sf
import torch
from lightning.pytorch.callbacks import BasePredictionWriter
from torch.utils.data import DataLoader, Dataset

from studio_sound.sim.dsp import resample

AUDIO_EXT = {".wav", ".flac", ".mp3", ".ogg", ".m4a"}


def load_cleaner(path: Path):
    """(CleanerModule in eval mode, its config) from a Lightning checkpoint."""
    from studio_sound.train.module import CleanerModule
    module = CleanerModule.load_from_checkpoint(path, map_location="cpu", weights_only=False)
    return module.eval(), module.cfg


class AudioFiles(Dataset):
    """Mono float32 audio at the model rate, one file per item."""

    def __init__(self, files: list[Path], sr: int):
        self.files, self.sr = files, sr

    def __len__(self):
        return len(self.files)

    def __getitem__(self, i):
        x, fsr = sf.read(str(self.files[i]), dtype="float32", always_2d=True)
        return {"audio": resample(x.mean(1), fsr, self.sr).astype(np.float32), "path": str(self.files[i])}


def first(batch):
    """collate for batch_size=1: keep the file's numpy array and path as they are."""
    return batch[0]


class WavWriter(BasePredictionWriter):
    def __init__(self, out: Path, sr: int, out_sr: int | None):
        super().__init__(write_interval="batch")
        self.out, self.sr, self.out_sr = out, sr, out_sr or sr

    def write_on_batch_end(self, trainer, pl_module, prediction, batch_indices, batch, batch_idx, dataloader_idx):
        name = Path(prediction["path"]).stem.replace("_degraded", "") + "_pred.wav"
        sf.write(self.out / name, resample(prediction["audio"], self.sr, self.out_sr), self.out_sr, subtype="PCM_24")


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
    p.add_argument("--batch", type=int, default=4, help="chunks per forward pass")
    p.add_argument("--out-sr", type=int, default=None, help="resample output (the app uses 48000)")
    p.add_argument("--accelerator", default="auto")
    p.add_argument("--devices", default="1")
    p.add_argument("--precision", default="32-true", help="e.g. bf16-mixed on a GPU")
    args = p.parse_args(argv)
    from studio_sound.train.callbacks import quiet_lightning
    quiet_lightning()
    module, cfg = load_cleaner(args.ckpt)
    sr = cfg["audio"]["sample_rate"]
    module.predict_cfg = {"chunk_s": args.chunk or cfg["audio"]["segment_seconds"], "overlap": args.overlap,
                          "batch": args.batch}
    files = [args.inp] if args.inp.is_file() else sorted(p for p in args.inp.rglob("*") if p.suffix.lower() in AUDIO_EXT)
    args.out.mkdir(parents=True, exist_ok=True)
    loader = DataLoader(AudioFiles(files, sr), batch_size=1, collate_fn=first, num_workers=2)  # one file per step
    devices = int(args.devices) if args.devices.isdigit() else args.devices
    trainer = L.Trainer(accelerator=args.accelerator, devices=devices, precision=args.precision, logger=False,
                        callbacks=[WavWriter(args.out, sr, args.out_sr)], enable_progress_bar=False,
                        enable_model_summary=False)
    trainer.predict(module, loader, return_predictions=False)
    if trainer.is_global_zero:
        print(f"restored {len(files)} file(s) → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
