"""Lightning callbacks: throughput / memory, plain JSON log lines, step timing for the GPU pilot."""

from __future__ import annotations

import json
import logging
import time
import warnings

import lightning as L
import torch


class _NoTips(logging.Filter):
    def filter(self, record):
        return "💡 Tip" not in record.getMessage()


def quiet_lightning() -> None:
    """Drop Lightning's product tips and an internal deprecation warning from job logs."""
    for name in ("lightning.pytorch.utilities.rank_zero", "lightning.fabric.utilities.rank_zero"):
        logging.getLogger(name).addFilter(_NoTips())
    warnings.filterwarnings("ignore", message=".*LeafSpec.*")
    warnings.filterwarnings("ignore", message=".*does not have many workers.*")
    warnings.filterwarnings("ignore", message=".*Checkpoint directory .* exists and is not empty.*")  # resume


def _sync(module: L.LightningModule) -> None:
    if module.device.type == "cuda":
        torch.cuda.synchronize(module.device)


class SpeedMonitor(L.Callback):
    """Logs perf/samples_per_s (all ranks), perf/data_wait_frac and perf/peak_mem_gb every
    ``log_every`` steps. ``sync=True`` waits for the GPU at every step (exact timing, a bit
    slower; the pilot uses it). Keeps a list of losses for the pilot's report."""

    def __init__(self, log_every: int = 50, sync: bool = False, keep_losses: bool = False):
        self.log_every, self.sync, self.keep_losses = log_every, sync, keep_losses
        self.losses: list[float] = []
        self.samples = 0
        self.wait = 0.0
        self.t_start = self.t_window = None
        self.win_samples, self.win_wait = 0, 0.0
        self._t_end = None

    def on_train_start(self, trainer, pl_module):
        if pl_module.device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(pl_module.device)
        self.t_start = self.t_window = self._t_end = time.perf_counter()

    def on_train_batch_start(self, trainer, pl_module, batch, batch_idx):
        now = time.perf_counter()
        w = now - self._t_end
        self.wait += w
        self.win_wait += w

    def on_train_batch_end(self, trainer, pl_module, outputs, batch, batch_idx):
        if self.sync:
            _sync(pl_module)
        n = batch[0].shape[0] * trainer.world_size
        self.samples += n
        self.win_samples += n
        if self.keep_losses and outputs is not None:
            self.losses.append(float(outputs["loss"]))
        step = trainer.global_step
        if step % self.log_every == 0 or step == 1:
            now = time.perf_counter()
            dt = max(now - self.t_window, 1e-9)
            pl_module.log("perf/samples_per_s", self.win_samples / dt, rank_zero_only=True)
            pl_module.log("perf/data_wait_frac", self.win_wait / dt, rank_zero_only=True)
            if pl_module.device.type == "cuda":
                pl_module.log("perf/peak_mem_gb", torch.cuda.max_memory_allocated(pl_module.device) / 2**30,
                              rank_zero_only=True)
            self.t_window, self.win_samples, self.win_wait = now, 0, 0.0
        self._t_end = time.perf_counter()

    def summary(self) -> dict:
        el = max(time.perf_counter() - (self.t_start or time.perf_counter()), 1e-9)
        return {"seconds": round(el, 1), "samples_per_s": round(self.samples / el, 2),
                "data_wait_frac": round(self.wait / el, 3)}


class PrintMetrics(L.Callback):
    """One JSON line per log step and per validation (rank 0), readable in cluster job logs
    without a progress bar."""

    def __init__(self, log_every: int = 50):
        self.log_every = log_every

    @staticmethod
    def _pick(trainer, prefixes) -> dict:
        return {k: round(float(v), 5) for k, v in trainer.callback_metrics.items() if k.startswith(prefixes)}

    def on_train_batch_end(self, trainer, pl_module, outputs, batch, batch_idx):
        step = trainer.global_step
        if trainer.is_global_zero and (step % self.log_every == 0 or step == 1):
            print(json.dumps({"step": step, **self._pick(trainer, ("train/", "perf/"))}), flush=True)

    def on_validation_end(self, trainer, pl_module):
        if trainer.is_global_zero and not trainer.sanity_checking:
            msg = {"val_step": trainer.global_step, **self._pick(trainer, ("val/",))}
            if getattr(pl_module, "input_baseline", None):
                msg["input_baseline"] = pl_module.input_baseline
            print(json.dumps(msg), flush=True)


class StepTimer(L.Callback):
    """GPU pilot: exact time per optimiser step after ``warmup`` steps (synchronised)."""

    def __init__(self, warmup: int = 2):
        self.warmup = warmup
        self.t0 = self.t1 = None
        self.timed = 0

    def on_train_batch_start(self, trainer, pl_module, batch, batch_idx):
        if batch_idx == self.warmup:
            _sync(pl_module)
            self.t0 = time.perf_counter()

    def on_train_batch_end(self, trainer, pl_module, outputs, batch, batch_idx):
        if batch_idx >= self.warmup:
            _sync(pl_module)
            self.t1 = time.perf_counter()
            self.timed = batch_idx - self.warmup + 1

    @property
    def step_s(self) -> float | None:
        return (self.t1 - self.t0) / self.timed if self.timed else None
