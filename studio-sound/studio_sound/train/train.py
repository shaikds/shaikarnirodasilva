"""Train the cleaner from a config with PyTorch Lightning.

    python -m studio_sound.train.train configs/experiments/repro_16k_denoise.yaml
    python -m studio_sound.train.train CONFIG train.devices=4          # DDP, Lightning starts the processes
    torchrun --nproc_per_node 4 -m studio_sound.train.train CONFIG train.devices=4   # also works
    python -m studio_sound.train.train configs/experiments/smoke.yaml --synthetic     # CPU smoke test

Writes to outputs/<name>/: ckpt_last.ckpt, ckpt_best.ckpt (Lightning checkpoints),
logs/version_N/metrics.csv, config.yaml, result.json, and appends a results line to docs/experiments.md
(not for --synthetic runs). Re-running the same command resumes from ckpt_last.ckpt.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import warnings
from pathlib import Path

import lightning as L
from lightning.pytorch.callbacks import ModelCheckpoint
from lightning.pytorch.loggers import CSVLogger
from lightning.pytorch.utilities.rank_zero import rank_zero_only

from studio_sound.config import dump_config, load_config
from studio_sound.train.callbacks import PrintMetrics, SpeedMonitor, quiet_lightning
from studio_sound.train.data import SimulatorDataModule
from studio_sound.train.module import VAL_METRICS, CleanerModule

ROOT = Path(__file__).resolve().parents[2]

# Our sampler handles resumption (see ResumableSampler); Lightning's generic warning doesn't apply.
warnings.filterwarnings("ignore", message=".*resuming from a checkpoint that ended before the epoch ended.*")
quiet_lightning()


def accelerator(cfg: dict) -> str:
    return {"auto": "auto", "cpu": "cpu", "cuda": "gpu", "gpu": "gpu"}[str(cfg.get("device", "auto")).split(":")[0]]


def precision(cfg: dict, acc: str) -> str:
    import torch
    gpu = acc == "gpu" or (acc == "auto" and torch.cuda.is_available())
    return "bf16-mixed" if cfg["train"].get("precision") == "bf16" and gpu else "32-true"


def build_trainer(cfg: dict, steps: int, callbacks: list, logger=None, **overrides) -> L.Trainer:
    tc = cfg["train"]
    acc = accelerator(cfg)
    devices = tc.get("devices", 1)
    multi = devices not in (1, "1") or tc.get("num_nodes", 1) > 1
    val_on = tc.get("val_n", 0) > 0
    kw = dict(
        accelerator=acc, devices=devices, num_nodes=tc.get("num_nodes", 1),
        strategy=tc.get("strategy", "ddp" if multi else "auto"),
        precision=precision(cfg, acc), max_steps=steps, max_epochs=-1,
        gradient_clip_val=tc.get("grad_clip", 5.0), accumulate_grad_batches=tc.get("accumulate_grad_batches", 1),
        val_check_interval=tc.get("val_every", 1000) if val_on else None, check_val_every_n_epoch=None,
        limit_val_batches=None if val_on else 0, num_sanity_val_steps=0,
        log_every_n_steps=tc.get("log_every", 50), logger=logger if logger is not None else False,
        callbacks=callbacks, default_root_dir=cfg["paths"]["outputs"],
        enable_progress_bar=tc.get("progress_bar", False), enable_model_summary=True,
        use_distributed_sampler=False, deterministic="warn" if cfg.get("deterministic") else None,
    )
    kw.update(overrides)
    return L.Trainer(**kw)


def log_experiment(cfg: dict, metrics: dict, notes: str) -> None:
    path = ROOT / "docs" / "experiments.md"
    line = (f"| {dt.date.today().isoformat()} | `{cfg['meta']['config_path']}` | "
            f"{', '.join(f'{k} {v}' for k, v in metrics.items())} | {notes} |\n")
    with open(path, "a") as f:
        f.write(line)


def train(cfg: dict, synthetic: bool = False, resume: bool = True, max_steps: int | None = None) -> dict:
    tc = cfg["train"]
    out = Path(cfg["paths"]["outputs"])
    out.mkdir(parents=True, exist_ok=True)
    L.seed_everything(cfg["seed"], workers=True, verbose=False)
    steps = min(tc["steps"], max_steps or tc["steps"])

    module = CleanerModule(cfg)
    dm = SimulatorDataModule(cfg, synthetic=synthetic)
    key = tc.get("val_metric", "fwssnr")
    callbacks = [
        SpeedMonitor(tc.get("log_every", 50)),
        PrintMetrics(tc.get("log_every", 50)),
        ModelCheckpoint(dirpath=out, filename="ckpt_last", every_n_train_steps=tc.get("ckpt_every", 2000),
                        save_top_k=1, enable_version_counter=False),
    ]
    if tc.get("val_n", 0) > 0:
        callbacks.append(ModelCheckpoint(dirpath=out, filename="ckpt_best", monitor=f"val/{key}",
                                         mode=VAL_METRICS[key][1], save_top_k=1, enable_version_counter=False,
                                         auto_insert_metric_name=False))
    loggers = [CSVLogger(out, name="logs")]  # logs/version_N/metrics.csv: one folder per (re)start
    if tc.get("tensorboard", False):
        from lightning.pytorch.loggers import TensorBoardLogger
        loggers.append(TensorBoardLogger(out, name="tb", version=""))
    trainer = build_trainer(cfg, steps, callbacks, loggers)

    if trainer.is_global_zero:
        (out / "config.yaml").write_text(dump_config(cfg))
        if module.load_report:
            print(json.dumps(module.load_report, default=str)[:2000], flush=True)
    last = out / "ckpt_last.ckpt"
    ckpt_path = str(last) if resume and last.exists() else None
    if ckpt_path and trainer.is_global_zero:
        print(f"resumed from {last}", flush=True)

    trainer.fit(module, datamodule=dm, ckpt_path=ckpt_path)
    trainer.save_checkpoint(last, weights_only=False)  # final state (every_n_train_steps may not land on the last step)

    result: dict = {"steps": trainer.global_step, "val_input_baseline": module.input_baseline or {}}
    if tc.get("val_n", 0) > 0:
        if module.last_val is None or module.last_val[0] != trainer.global_step:
            trainer.validate(module, datamodule=dm, verbose=False)
        result["val_final"] = module.last_val[1]
        result["val_input_baseline"] = module.input_baseline or {}
    if trainer.is_global_zero:
        (out / "result.json").write_text(json.dumps(result, indent=2))
        if not synthetic and "val_final" in result:
            log_experiment(cfg, {f"val_{k}": v for k, v in result["val_final"].items()},
                           f"{result['steps']} steps; input baseline {result['val_input_baseline']}")
    return result


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("config")
    p.add_argument("overrides", nargs="*")
    p.add_argument("--synthetic", action="store_true", help="synthetic ingredients (no data; smoke tests)")
    p.add_argument("--no-resume", action="store_true")
    p.add_argument("--max-steps", type=int)
    args = p.parse_intermixed_args(argv)
    cfg = load_config(args.config, args.overrides)
    if args.synthetic:
        o = Path(cfg["paths"]["outputs"])
        cfg["paths"]["outputs"] = str(o.with_name(o.name + "_synthetic"))
    result = train(cfg, args.synthetic, not args.no_resume, args.max_steps)
    if rank_zero_only.rank == 0:
        print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
