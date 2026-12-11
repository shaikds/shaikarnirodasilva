"""Ingredient pools for the simulator: clean sources, noises, room IRs, mic IRs.

A pool hands out mono float32 audio at the simulator's sample rate. ``ManifestPool``
reads files listed in ``data/manifests/*.csv`` (cluster); ``SyntheticPool`` makes
audio on the fly (tests, previews without data).
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

import numpy as np
import soundfile as sf

from studio_sound.sim import synth
from studio_sound.sim.dsp import resample
from studio_sound.utils import MIX_SEP


class Pool(Protocol):
    name: str

    def __len__(self) -> int: ...

    def item(self, rng: np.random.Generator, seconds: float | None = None) -> tuple[np.ndarray, dict]:
        """Random file (or random ``seconds``-long segment of one). Returns (audio, meta)."""


@dataclass
class Entry:
    path: Path
    duration: float
    sample_rate: int
    dataset: str = ""
    label: str = ""
    extra: tuple[Path, ...] = ()  # more files summed with ``path`` (a drum kit's microphones)


def read_manifests(manifest_dir: Path, datasets: list[str], splits: list[str], data_root: Path) -> list[Entry]:
    entries = []
    for name in datasets:
        path = manifest_dir / f"{name}.csv"
        if not path.exists():
            raise FileNotFoundError(f"{path} missing: build it on the cluster (python -m studio_sound.data.manifest {name})")
        with open(path, newline="") as f:
            for r in csv.DictReader(f):
                if r["split"] in splits:
                    first, *more = [data_root / q for q in r["path"].split(MIX_SEP)]
                    entries.append(Entry(first, float(r["duration"]), int(r["sample_rate"]),
                                         r["dataset"], r.get("label", ""), tuple(more)))
    if not entries:
        raise ValueError(f"no rows for {datasets} in splits {splits}")
    return entries


def load_mono(path: Path, sr: int, start_s: float = 0.0, seconds: float | None = None,
              file_sr: int | None = None) -> np.ndarray:
    file_sr = file_sr or sf.info(str(path)).samplerate
    start = int(start_s * file_sr)
    frames = -1 if seconds is None else int(round(seconds * file_sr))
    x, fsr = sf.read(str(path), start=start, frames=frames, dtype="float32", always_2d=True)
    return resample(x.mean(axis=1), fsr, sr)


def load_entry(e: Entry, sr: int, start_s: float = 0.0, seconds: float | None = None) -> np.ndarray:
    """Mono audio of a pool entry; a multi-file entry (drum kit) is the sum of its files.

    Each added file is flipped if it is anti-correlated with the sum so far (a snare-bottom mic is often recorded
    in opposite polarity and would otherwise cancel the snare-top mic).
    """
    x = load_mono(e.path, sr, start_s, seconds, e.sample_rate)
    if not e.extra:
        return x
    for q in e.extra:
        y = load_mono(q, sr, start_s, seconds, e.sample_rate)
        n = min(len(x), len(y))
        x, y = x[:n], y[:n]
        x = x + (y if float(np.dot(x, y)) >= 0 else -y)
    return x


def instrument_group(e: Entry) -> str:
    """Instrument family of a source entry, from its RawStems label (``Rhy/DK/KIT``, ``Gtr/EG/..``): drums,
    percussion, guitar_acoustic, guitar_electric, bass, keys, synth, orch, misc."""
    if e.dataset == "guitarset":
        return "guitar_acoustic"
    p = e.label.split("/")
    if e.label.startswith("Rhy/DK"):
        return "drums"
    if p[0] == "Rhy":
        return "percussion"
    if e.label.startswith("Gtr/AG"):
        return "guitar_acoustic"
    if p[0] == "Gtr":
        return "guitar_electric"
    if p[0] in ("Bass", "Bss"):
        return "bass"
    if p[0] == "Kbs":
        return "keys"
    return p[0].lower()


class ManifestPool:
    """Draws one file. By default longer files are picked more often (uniform over time).

    ``balance`` = ``{"by": "instrument" | "dataset", "weights": {group: weight}}`` picks a group first (listed
    weights; unlisted groups 1.0; 0 = never) and a file inside it by duration, so a few big groups (electric
    guitar is 40% of RawStems' hours) don't dominate.
    """

    def __init__(self, name: str, entries: list[Entry], sr: int, balance: dict | None = None):
        self.name, self.entries, self.sr = name, entries, sr
        d = np.array([e.duration for e in entries], np.float64)
        if not balance:
            self.p = d / d.sum()
            return
        by = balance.get("by", "instrument")
        keys = [instrument_group(e) if by == "instrument" else e.dataset for e in entries]
        weights = balance.get("weights", {})
        gw = {g: float(weights.get(g, 1.0)) for g in set(keys)}
        gd = {g: sum(di for di, k in zip(d, keys) if k == g) for g in gw}
        w = np.array([gw[k] / gd[k] * di for k, di in zip(keys, d)], np.float64)
        if w.sum() <= 0:
            raise ValueError(f"balance weights for {name} leave nothing to sample")
        self.p = w / w.sum()
        self.group_share = {g: round(sum(p for p, k in zip(self.p, keys) if k == g), 4) for g in gw}

    def __len__(self):
        return len(self.entries)

    def item(self, rng, seconds=None, weight_by_duration: bool = True):
        e = self.entries[rng.choice(len(self.entries), p=self.p if weight_by_duration else None)]
        if seconds is None or e.duration <= seconds:
            x = load_entry(e, self.sr)
            start = 0.0
        else:
            start = float(rng.uniform(0, e.duration - seconds))
            x = load_entry(e, self.sr, start, seconds)
        return x, {"file": str(e.path.name) + (f"+{len(e.extra)}" if e.extra else ""), "dataset": e.dataset, "label": e.label, "start": round(start, 3)}


class SyntheticPool:
    """kind: instrument | noise | rir | mic_ir"""

    def __init__(self, kind: str, sr: int, size: int = 1000):
        self.name, self.kind, self.sr, self.size = f"synthetic_{kind}", kind, sr, size

    def __len__(self):
        return self.size

    def item(self, rng, seconds=None):
        sr = self.sr
        seconds = seconds or 10.0
        if self.kind == "instrument":
            x = synth.instrument(rng, seconds, sr)
        elif self.kind == "noise":
            n = int(seconds * sr)
            x = synth.babble_like(rng, n, sr) if rng.random() < 0.5 else synth.colored_noise(rng, n, rng.uniform(-6, 0))
        elif self.kind == "rir":
            x = synth.exp_rir(rng, sr, rt60=float(rng.uniform(0.2, 1.0)), drr_db=float(rng.uniform(-6, 10)))
        elif self.kind == "mic_ir":
            x = synth.mic_ir(rng, sr)
        else:
            raise ValueError(self.kind)
        return x, {"file": f"{self.kind}#{int(rng.integers(1 << 30))}", "dataset": self.name, "label": "", "start": 0.0}


class PraRirPool:
    """Room IRs simulated with pyroomacoustics (shoebox, image source method)."""

    name = "pyroomacoustics"

    def __init__(self, sr: int, rt60=(0.2, 1.2), distance=(0.3, 5.0), size=1000, max_order_cap: int = 60):
        """``max_order_cap``: low caps truncate the tail (order 12 gives ~0.36 s whatever the
        RT60); full order costs up to ~1.5 s per room. Prefer the pre-generated bank
        (scripts/make_pra_rirs.py) for training; this on-the-fly pool is a fallback."""
        import pyroomacoustics  # noqa: F401  (fail early if missing)
        self.sr, self.rt60, self.distance, self.size = sr, rt60, distance, size
        self.max_order_cap = max_order_cap

    def __len__(self):
        return self.size

    def item(self, rng, seconds=None):
        import pyroomacoustics as pra
        for _ in range(20):
            dims = rng.uniform([3, 3, 2.4], [12, 10, 4.5])
            rt60 = float(rng.uniform(*self.rt60))
            mic = rng.uniform([0.5, 0.5, 1.0], dims - [0.5, 0.5, 0.5])
            direction = rng.standard_normal(3)
            direction[2] *= 0.2
            direction /= np.linalg.norm(direction)
            src = mic + direction * rng.uniform(*self.distance)
            if not (np.all(src > 0.3) and np.all(src < dims - 0.3)):
                continue
            # Sabine overshoots for image-source rooms (asked 0.5 s, measured ~0.75 s):
            # re-aim the design RT60 until the measured one lands near the target.
            design, h, measured = rt60, None, None
            for _ in range(3):
                try:
                    e_abs, max_order = pra.inverse_sabine(design, dims)
                except ValueError:
                    break
                room = pra.ShoeBox(dims, fs=self.sr, materials=pra.Material(e_abs),
                                   max_order=min(max_order, self.max_order_cap))
                room.add_source(src)
                room.add_microphone(mic)
                room.compute_rir()
                h = np.asarray(room.rir[0][0], np.float32)
                measured = float(pra.experimental.measure_rt60(h, fs=self.sr))
                if abs(measured - rt60) / rt60 < 0.15:
                    break
                design *= rt60 / measured
            if h is None:
                continue
            dist = float(np.linalg.norm(src - mic))
            return h, {"file": "pra", "dataset": "pyroomacoustics",
                       "label": f"rt60={measured:.2f},d={dist:.2f},dims={'x'.join(f'{v:.1f}' for v in dims)}",
                       "start": 0.0}
        return synth.exp_rir(rng, self.sr), {"file": "fallback_exp", "dataset": "synthetic", "label": "", "start": 0.0}


class MixPool:
    """Pick one of several pools by weight."""

    def __init__(self, pools: list, weights: list[float] | None = None):
        self.pools = pools
        w = np.array(weights or [1.0] * len(pools), np.float64)
        self.p = w / w.sum()
        self.name = "+".join(p.name for p in pools)

    def __len__(self):
        return sum(len(p) for p in self.pools)

    def item(self, rng, seconds=None):
        return self.pools[rng.choice(len(self.pools), p=self.p)].item(rng, seconds)


def build_pools(cfg: dict, data_root: Path, split: str, synthetic: bool = False) -> dict:
    """Pools for each simulator ingredient from ``cfg['sim']['pools']``."""
    sr = cfg["audio"]["sample_rate"]
    pc = cfg["sim"]["pools"]
    if synthetic:
        return {k: SyntheticPool(kind, sr) for k, kind in
                [("source", "instrument"), ("noise", "noise"), ("rir", "rir"), ("mic_ir", "mic_ir")]}
    manifests = Path(cfg["paths"]["manifests"])
    out = {}
    for key in ("source", "noise", "rir", "mic_ir"):
        spec = pc.get(key) or {}
        pools, weights = [], []
        if spec.get("datasets"):
            pools.append(ManifestPool(key, read_manifests(manifests, spec["datasets"], [split], data_root), sr,
                                      spec.get("balance")))
            weights.append(1.0 - spec.get("simulated_fraction", 0.0))
        if key == "rir" and spec.get("simulated_fraction", 0.0) > 0:
            pools.append(PraRirPool(sr))
            weights.append(spec["simulated_fraction"])
        if pools:
            out[key] = pools[0] if len(pools) == 1 else MixPool(pools, weights)
    return out


PoolFactory = Callable[[dict, Path, str], dict]
