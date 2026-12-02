"""Datasets that draw training pairs from the damage simulator."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset

from studio_sound.sim.pools import build_pools
from studio_sound.sim.simulator import DamageSimulator


class SimulatedPairs(Dataset):
    """Item i = simulator.sample(offset + i): deterministic, so every worker / rank can build
    its own simulator and the same index always gives the same pair. Pools are built lazily
    inside each worker (file handles don't cross process boundaries)."""

    def __init__(self, cfg: dict, data_root: Path, split: str, length: int, seed: int, offset: int = 0,
                 synthetic: bool = False):
        self.cfg, self.data_root, self.split = cfg, data_root, split
        self.length, self.seed, self.offset, self.synthetic = length, seed, offset, synthetic
        self._sim = None

    def __len__(self):
        return self.length

    def _simulator(self):
        if self._sim is None:
            pools = build_pools(self.cfg, self.data_root, self.split, synthetic=self.synthetic)
            self._sim = DamageSimulator(self.cfg, pools, seed=self.seed)
        return self._sim

    def __getitem__(self, i):
        ex = self._simulator().sample(self.offset + int(i))
        return torch.from_numpy(ex["degraded"]), torch.from_numpy(ex["target"])


def fixed_eval_set(cfg: dict, data_root: Path, split: str, n: int, seed: int, synthetic: bool = False):
    """A fixed list of (degraded, target) numpy pairs for validation/test."""
    ds = SimulatedPairs(cfg, data_root, split, n, seed=seed, synthetic=synthetic)
    return [tuple(t.numpy() for t in ds[i]) for i in range(n)]


def worker_init(_):
    np.random.seed(torch.initial_seed() % 2**32)
