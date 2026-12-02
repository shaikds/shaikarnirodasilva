"""Train the cleaner from a config.

    python -m studio_sound.train.train configs/experiments/repro_16k_denoise.yaml
    torchrun --nproc_per_node 4 -m studio_sound.train.train CONFIG          # DDP
    python -m studio_sound.train.train configs/experiments/smoke.yaml --synthetic   # CPU smoke test

Writes to outputs/<name>/: ckpt_last.pt, ckpt_best.pt, train.jsonl, val.jsonl, result.json,
and appends a results line to docs/experiments.md (not for --synthetic runs).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.distributed as dist
from torch.utils.data import DataLoader, DistributedSampler

from studio_sound.config import dump_config, load_config
from studio_sound.eval.metrics import fwssnr, lsd, multi_mel_snr
from studio_sound.models.bs_roformer import BSRoFormerCleaner, build_model
from studio_sound.train.data import SimulatedPairs, fixed_eval_set, worker_init
from studio_sound.train.losses import RestorationLoss
from studio_sound.utils import data_root, get_device, seed_everything

ROOT = Path(__file__).resolve().parents[2]


# ------------------------------------------------------------------ setup helpers

def ddp_setup():
    if int(os.environ.get("WORLD_SIZE", "1")) > 1:
        backend = "nccl" if torch.cuda.is_available() else "gloo"
        dist.init_process_group(backend)
        rank, world = dist.get_rank(), dist.get_world_size()
        local = int(os.environ.get("LOCAL_RANK", 0))
        if torch.cuda.is_available():
            torch.cuda.set_device(local)
        return rank, world, local
    return 0, 1, 0


def param_groups(model: torch.nn.Module, tc: dict) -> list[dict]:
    """Freeze ``train.freeze`` prefixes; ``train.lr_mult`` {prefix: multiplier} for the rest."""
    freeze = tuple(tc.get("freeze", []) or [])
    mults = tc.get("lr_mult", {}) or {}
    groups: dict[float, list] = {}
    for name, p in model.named_parameters():
        if freeze and name.startswith(freeze):
            p.requires_grad_(False)
            continue
        m = next((v for k, v in sorted(mults.items(), key=lambda kv: -len(kv[0])) if name.startswith(k)), 1.0)
        groups.setdefault(float(m), []).append(p)
    return [{"params": ps, "lr": tc["lr"] * m, "lr_mult": m} for m, ps in groups.items()]


def lr_at(step: int, tc: dict) -> float:
    """Linear warmup, then cosine down to min_lr_ratio · lr. Returns a factor."""
    warm, total = tc.get("warmup_steps", 0), tc["steps"]
    if step < warm:
        return (step + 1) / warm
    prog = min(1.0, (step - warm) / max(1, total - warm))
    floor = tc.get("min_lr_ratio", 0.05)
    return floor + (1 - floor) * 0.5 * (1 + math.cos(math.pi * prog))


@torch.no_grad()
def evaluate_pairs(model: BSRoFormerCleaner, pairs, sr: int, device, batch: int = 8, amp=None) -> dict:
    model.eval()
    scores = {"fwssnr": [], "multi_mel_snr": [], "lsd": []}
    for i in range(0, len(pairs), batch):
        chunk = pairs[i:i + batch]
        x = torch.from_numpy(np.stack([c[0] for c in chunk])).to(device)
        with amp() if amp else torch.autocast("cpu", enabled=False):
            y = model(x).float().cpu().numpy()
        for (deg, ref), out in zip(chunk, y):
            scores["fwssnr"].append(fwssnr(out, ref, sr))
            scores["multi_mel_snr"].append(multi_mel_snr(out, ref, sr))
            scores["lsd"].append(lsd(out, ref, sr))
    model.train()
    return {k: round(float(np.mean(v)), 4) for k, v in scores.items()}


def input_baseline(pairs, sr) -> dict:
    return {"fwssnr": round(float(np.mean([fwssnr(d, r, sr) for d, r in pairs])), 4),
            "multi_mel_snr": round(float(np.mean([multi_mel_snr(d, r, sr) for d, r in pairs])), 4),
            "lsd": round(float(np.mean([lsd(d, r, sr) for d, r in pairs])), 4)}


def log_experiment(cfg: dict, metrics: dict, notes: str) -> None:
    path = ROOT / "docs" / "experiments.md"
    line = (f"| {dt.date.today().isoformat()} | `{cfg['meta']['config_path']}` | "
            f"{', '.join(f'{k} {v}' for k, v in metrics.items())} | {notes} |\n")
    with open(path, "a") as f:
        f.write(line)


# ------------------------------------------------------------------ main loop

def train(cfg: dict, synthetic: bool = False, resume: bool = True, max_steps: int | None = None) -> dict:
    rank, world, local = ddp_setup()
    is_main = rank == 0
    tc = cfg["train"]
    device = get_device(cfg.get("device", "auto"))
    if device.type == "cuda":
        device = torch.device("cuda", local)
    seed_everything(cfg["seed"] + rank, cfg.get("deterministic", False))
    out = Path(cfg["paths"]["outputs"])
    sr = cfg["audio"]["sample_rate"]
    if is_main:
        out.mkdir(parents=True, exist_ok=True)
        (out / "config.yaml").write_text(dump_config(cfg))

    if cfg["model"].get("pretrained"):  # architecture + STFT come from the checkpoint
        from studio_sound.models.pretrained import build_for_config
        model, report = build_for_config(cfg["model"])
        if is_main:
            print(json.dumps(report, default=str)[:2000])
    else:
        model = build_model(cfg["model"], cfg["stft"])
    model.cfg.grad_checkpointing = bool(tc.get("grad_checkpointing", False))
    if tc.get("init_from"):  # previous fine-tuning phase (model weights only, fresh optimizer)
        model.load_state_dict(torch.load(tc["init_from"], map_location="cpu", weights_only=False)["model"])
        if is_main:
            print(f"initialised from {tc['init_from']}")
    model.to(device)
    groups = param_groups(model, tc)
    opt = torch.optim.AdamW(groups, lr=tc["lr"], betas=(0.9, 0.99), weight_decay=tc.get("weight_decay", 0.0))
    loss_fn = RestorationLoss(**tc.get("loss", {})).to(device)
    use_bf16 = tc.get("precision") == "bf16" and device.type == "cuda"
    amp = (lambda: torch.autocast("cuda", dtype=torch.bfloat16)) if use_bf16 else None

    step, best = 0, -float("inf")
    ckpt = out / "ckpt_last.pt"
    if resume and ckpt.exists():
        state = torch.load(ckpt, map_location="cpu", weights_only=False)
        model.load_state_dict(state["model"])
        opt.load_state_dict(state["opt"])
        step, best = state["step"], state.get("best", best)
        if is_main:
            print(f"resumed from {ckpt} at step {step}")
    ddp_model = torch.nn.parallel.DistributedDataParallel(model, device_ids=[local] if device.type == "cuda" else None) \
        if world > 1 else model

    steps = min(tc["steps"], max_steps or tc["steps"])
    bs = tc["batch_size"]
    root = data_root()
    train_ds = SimulatedPairs(cfg, root, "train", length=steps * bs * world, seed=cfg["seed"],
                              offset=0, synthetic=synthetic)
    sampler = DistributedSampler(train_ds, world, rank, shuffle=False) if world > 1 else None
    remaining = list(range(step * bs * world, len(train_ds)))  # resume: skip examples already seen
    loader = DataLoader(torch.utils.data.Subset(train_ds, remaining) if sampler is None else train_ds,
                        batch_size=bs, sampler=sampler, num_workers=tc.get("num_workers", 0),
                        worker_init_fn=worker_init, pin_memory=device.type == "cuda", drop_last=True,
                        persistent_workers=tc.get("num_workers", 0) > 0)

    val_pairs, baseline = [], {}
    if is_main and tc.get("val_n", 0) > 0:
        val_pairs = fixed_eval_set(cfg, root, "val", tc["val_n"], seed=cfg["seed"] + 10_000, synthetic=synthetic)
        baseline = input_baseline(val_pairs, sr)
        print(f"val input baseline: {baseline}")

    model.train()
    t0, seen = time.time(), 0
    for deg, tgt in loader:
        if step >= steps:
            break
        deg, tgt = deg.to(device, non_blocking=True), tgt.to(device, non_blocking=True)
        for g in opt.param_groups:
            g["lr"] = tc["lr"] * g.get("lr_mult", 1.0) * lr_at(step, tc)
        with amp() if amp else torch.autocast("cpu", enabled=False):
            pred = ddp_model(deg)
        loss, parts = loss_fn(pred.float(), tgt)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        gn = torch.nn.utils.clip_grad_norm_(model.parameters(), tc.get("grad_clip", 5.0))
        opt.step()
        step += 1
        seen += deg.shape[0] * world
        if is_main and (step % tc.get("log_every", 50) == 0 or step == 1):
            el = time.time() - t0
            rec = {"step": step, "loss": round(loss.item(), 5), **parts, "grad_norm": round(float(gn), 3),
                   "lr": opt.param_groups[0]["lr"], "samples_per_s": round(seen / el, 2)}
            if device.type == "cuda":
                rec["peak_mem_gb"] = round(torch.cuda.max_memory_allocated(device) / 2**30, 2)
            print(json.dumps(rec), flush=True)
            with open(out / "train.jsonl", "a") as f:
                f.write(json.dumps(rec) + "\n")
        if is_main and val_pairs and (step % tc.get("val_every", 1000) == 0 or step == steps):
            v = evaluate_pairs(model, val_pairs, sr, device, amp=amp)
            print(f"val step {step}: {v}", flush=True)
            with open(out / "val.jsonl", "a") as f:
                f.write(json.dumps({"step": step, **v}) + "\n")
            key = tc.get("val_metric", "fwssnr")
            score = v[key] if key != "lsd" else -v[key]
            if score > best:
                best = score
                torch.save({"model": model.state_dict(), "step": step, "val": v, "cfg": cfg}, out / "ckpt_best.pt")
        if is_main and (step % tc.get("ckpt_every", 2000) == 0 or step == steps):
            torch.save({"model": model.state_dict(), "opt": opt.state_dict(), "step": step, "best": best, "cfg": cfg},
                       ckpt)

    result: dict = {"steps": step, "val_input_baseline": baseline}
    if is_main and val_pairs:
        result["val_final"] = evaluate_pairs(model, val_pairs, sr, device, amp=amp)
        (out / "result.json").write_text(json.dumps(result, indent=2))
        if not synthetic:
            log_experiment(cfg, {f"val_{k}": v for k, v in result["val_final"].items()},
                           f"{step} steps; input baseline {baseline}")
    if world > 1:
        dist.destroy_process_group()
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
        cfg["paths"]["outputs"] = str(Path(cfg["paths"]["outputs"]).with_name(Path(cfg["paths"]["outputs"]).name + "_synthetic"))
    print(json.dumps(train(cfg, args.synthetic, not args.no_resume, args.max_steps)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
