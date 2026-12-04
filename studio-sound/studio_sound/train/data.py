"""Data for training: simulator pairs as a Dataset, wrapped in a LightningDataModule."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import lightning as L
import torch
from torch.utils.data import DataLoader, Dataset, Sampler

from studio_sound.sim.pools import build_pools
from studio_sound.sim.simulator import DamageSimulator
from studio_sound.utils import data_root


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


class ResumableSampler(Sampler[int]):
    """Example indices for one rank, starting where training stopped.

    Every optimiser step consumes ``per_step`` = batch × world × accumulation consecutive
    examples; rank r takes start+r, start+r+world, ... ``start_fn`` is read when iteration
    begins (after Lightning restores a checkpoint), so a resumed run continues with new
    examples instead of replaying the first ones. Handles DDP itself (Trainer is built with
    ``use_distributed_sampler=False``)."""

    def __init__(self, total: int, rank: int, world: int, start_fn: Callable[[], int]):
        self.total, self.rank, self.world, self.start_fn = total, rank, world, start_fn

    def __iter__(self):
        return iter(range(self.start_fn() + self.rank, self.total, self.world))

    def __len__(self):
        return len(range(self.rank, self.total, self.world))


class SimulatorDataModule(L.LightningDataModule):
    """Train: endless simulator pairs, exactly ``max_steps`` optimiser steps' worth.
    Val: a fixed set of ``train.val_n`` pairs from the val split (seed + 10000), identical
    on every rank (each rank scores the whole set, so the numbers are exact)."""

    def __init__(self, cfg: dict, synthetic: bool = False, root: Path | None = None):
        super().__init__()
        self.cfg, self.synthetic = cfg, synthetic
        self.root = root if root is not None else data_root()
        self.tc = cfg["train"]

    def _loader_kwargs(self, workers: int) -> dict:
        return {"num_workers": workers, "pin_memory": torch.cuda.is_available(),
                "persistent_workers": workers > 0, **({"prefetch_factor": 4} if workers > 0 else {})}

    def train_dataloader(self):
        t, bs = self.trainer, self.tc["batch_size"]
        per_step = bs * t.world_size * t.accumulate_grad_batches
        total = t.max_steps * per_step
        ds = SimulatedPairs(self.cfg, self.root, "train", length=total, seed=self.cfg["seed"],
                            synthetic=self.synthetic)
        sampler = ResumableSampler(total, t.global_rank, t.world_size, lambda: t.global_step * per_step)
        return DataLoader(ds, batch_size=bs, sampler=sampler, drop_last=True,
                          **self._loader_kwargs(self.tc.get("num_workers", 0)))

    def val_dataloader(self):
        n = self.tc.get("val_n", 0)
        ds = SimulatedPairs(self.cfg, self.root, "val", length=n, seed=self.cfg["seed"] + 10_000,
                            synthetic=self.synthetic)
        return DataLoader(ds, batch_size=self.tc.get("val_batch_size", 8), shuffle=False,
                          **self._loader_kwargs(min(2, self.tc.get("num_workers", 0))))
