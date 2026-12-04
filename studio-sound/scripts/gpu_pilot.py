"""Phase 1 task 6: GPU pilot. Measures what phase 2 training will cost on one RTX 4090.

    python scripts/gpu_pilot.py configs/experiments/gpu_pilot.yaml           # on the cluster
    python scripts/gpu_pilot.py configs/experiments/gpu_pilot.yaml --dry-run  # CPU, tiny random model
    python scripts/gpu_pilot.py configs/experiments/gpu_pilot.yaml --estimate-only  # re-plan from pilot.json

Steps
1. Load BS-RoFormer-SW (architecture + STFT from the checkpoint), new direct head (identity at init).
2. Memory/speed sweep: for each segment length and mode (full = phase C, head_only = phase A),
   double the batch until out-of-memory, then try the midpoint. Each probe is a short
   Lightning ``Trainer.fit`` of the project's CleanerModule: bf16-mixed, gradient
   checkpointing, gradient clipping, AdamW. Random input (speed of the model alone).
3. Simulator throughput: pairs/s from one data worker on the real pools.
4. End-to-end: real training (CleanerModule + SimulatorDataModule, i.e. the same code as
   phase 2) on simulator output at the chosen setting for ``e2e_minutes`` (Trainer max_time).
5. GPU-days estimate for the phase 2 cleaner from the ``pilot.phase2`` assumptions.

Writes outputs/<name>/pilot.json and docs/pilot.md (dry runs write outputs/<name>_dryrun/ only).
"""

from __future__ import annotations

import argparse
import copy
import gc
import json
import math
import platform
import sys
import time
from pathlib import Path

import lightning as L
import torch
from torch.utils.data import DataLoader, Dataset

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from studio_sound.config import load_config  # noqa: E402
from studio_sound.models.bs_roformer import build_model  # noqa: E402
from studio_sound.train.callbacks import SpeedMonitor, StepTimer, quiet_lightning  # noqa: E402
from studio_sound.train.data import SimulatedPairs, SimulatorDataModule  # noqa: E402
from studio_sound.train.module import CleanerModule  # noqa: E402
from studio_sound.train.train import build_trainer  # noqa: E402
from studio_sound.utils import data_root  # noqa: E402

BACKBONE = ["band_split.", "layers.", "final_norm."]
WARMUP = 2
DRY_RUN = {
    "device": "cpu",
    "model": {"pretrained": None, "params": {"dim": 32, "depth": 1, "heads": 2, "dim_head": 16, "audio_channels": 2}},
    "stft": {"n_fft": 512, "hop_length": 128, "win_length": 512},
    "pilot": {"segments_s": [0.5, 1.0], "max_batch": 2, "probe_steps": 1, "sim_seconds": 2, "e2e_minutes": 0.05},
    "train": {"num_workers": 0, "precision": "fp32"},
    "audio": {"segment_seconds": 1.0},
}


def deep_update(d: dict, u: dict) -> dict:
    for k, v in u.items():
        d[k] = deep_update(d.get(k, {}) or {}, v) if isinstance(v, dict) and v else v
    return d


# ------------------------------------------------------------------ model + modes

def load_model(cfg: dict):
    if cfg["model"].get("pretrained"):
        from studio_sound.models.pretrained import build_for_config
        model, report = build_for_config(cfg["model"])
    else:
        model, report = build_model(cfg["model"], cfg["stft"]), {"note": "random init (no checkpoint)"}
    report["params_M"] = round(sum(p.numel() for p in model.parameters()) / 1e6, 2)
    return model, report


def mode_cfg(cfg: dict, mode: str, **train) -> dict:
    """Config for one pilot run: phase A (head_only) freezes the backbone; constant LR;
    one GPU, no validation, no checkpoints."""
    c = copy.deepcopy(cfg)
    c["train"].update(freeze=BACKBONE if mode == "head_only" else [], lr_mult={}, warmup_steps=0,
                      min_lr_ratio=1.0, steps=10**9, devices=1, num_nodes=1, val_n=0, init_from=None, **train)
    return c


def pilot_trainer(cfg: dict, steps: int, callbacks: list, **kw) -> L.Trainer:
    return build_trainer(cfg, steps, callbacks, enable_checkpointing=False, enable_model_summary=False, **kw)


def free():
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def is_oom(e: BaseException) -> bool:
    return isinstance(e, torch.OutOfMemoryError) or "out of memory" in str(e).lower()


# ------------------------------------------------------------------ 2. sweep

class RandomPairs(Dataset):
    """Noise in, same noise as target: measures the model, not the data pipeline."""

    def __init__(self, n_items: int, n_samples: int):
        self.n_items, self.n_samples = n_items, n_samples

    def __len__(self):
        return self.n_items

    def __getitem__(self, i):
        x = 0.1 * torch.randn(self.n_samples, generator=torch.Generator().manual_seed(i))
        return x, x


def probe(model, mode, seg_s, batch, cfg, steps) -> dict:
    """One Lightning fit of WARMUP + steps optimiser steps; time the last ``steps``."""
    rec = {"mode": mode, "segment_s": seg_s, "batch": batch}
    c = mode_cfg(cfg, mode, batch_size=batch)
    n = int(round(seg_s * c["audio"]["sample_rate"]))
    loader = DataLoader(RandomPairs((WARMUP + steps) * batch, n), batch_size=batch, num_workers=0)
    timer = StepTimer(WARMUP)
    module = CleanerModule(c, model=model)
    trainer = pilot_trainer(c, WARMUP + steps, [timer])
    oom = False
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    try:
        trainer.fit(module, train_dataloaders=loader)
    except (RuntimeError, torch.OutOfMemoryError) as e:
        if not is_oom(e):
            raise
        oom = True
    if oom:
        rec.update(ok=False, error="OOM")
    else:
        dt = timer.step_s
        rec.update(ok=True, step_s=round(dt, 4), samples_per_s=round(batch / dt, 2),
                   audio_s_per_s=round(batch * seg_s / dt, 1))
        if torch.cuda.is_available():
            rec["peak_gb"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
            rec["reserved_gb"] = round(torch.cuda.max_memory_reserved() / 2**30, 2)
    del trainer, module
    model.zero_grad(set_to_none=True)
    free()
    return rec


def sweep(model, cfg, log) -> list[dict]:
    pc = cfg["pilot"]
    out = []
    for mode in pc.get("modes", ["full", "head_only"]):
        for seg in pc["segments_s"]:
            b, last_ok, first_bad = 1, 0, None
            while b <= pc["max_batch"]:
                r = probe(model, mode, seg, b, cfg, pc["probe_steps"])
                out.append(r)
                log(r)
                if not r["ok"]:
                    first_bad = b
                    break
                last_ok, b = b, b * 2
            if last_ok and first_bad and first_bad - last_ok > 1:
                mid = (last_ok + first_bad) // 2
                r = probe(model, mode, seg, mid, cfg, pc["probe_steps"])
                out.append(r)
                log(r)
            if last_ok == 0:  # batch 1 doesn't fit: longer segments won't either
                break
    return out


def best_per_segment(rows: list[dict]) -> dict:
    """{(mode, segment): row with the largest fitting batch}."""
    best = {}
    for r in rows:
        if r["ok"]:
            k = (r["mode"], r["segment_s"])
            if k not in best or r["batch"] > best[k]["batch"]:
                best[k] = r
    return best


# ------------------------------------------------------------------ 3. simulator

def sim_throughput(cfg, synthetic, seconds) -> dict:
    ds = SimulatedPairs(cfg, data_root(), "train", length=10**9, seed=cfg["seed"], synthetic=synthetic)
    ds[0]  # build pools outside the timing
    t, n = time.perf_counter(), 0
    while time.perf_counter() - t < seconds:
        ds[n + 1]
        n += 1
    dt = time.perf_counter() - t
    seg = cfg["audio"]["segment_seconds"]
    return {"segment_s": seg, "pairs_per_s_per_worker": round(n / dt, 3),
            "audio_s_per_s_per_worker": round(n * seg / dt, 2), "n": n}


# ------------------------------------------------------------------ 4. end-to-end

def end_to_end(model, cfg, seg_s, batch, minutes, synthetic, log) -> dict:
    """Real training (the project's LightningModule + DataModule) on simulator output."""
    c = mode_cfg(cfg, "full", batch_size=batch, log_every=50)
    c["audio"]["segment_seconds"] = seg_s
    workers = c["train"].get("num_workers", 0)
    speed = SpeedMonitor(50, sync=True, keep_losses=True)
    module = CleanerModule(c, model=model)
    trainer = pilot_trainer(c, 10**7, [speed], max_time={"seconds": minutes * 60})
    trainer.fit(module, datamodule=SimulatorDataModule(c, synthetic=synthetic))
    losses = speed.losses
    k = max(1, len(losses) // 10)
    s = speed.summary()
    rec = {"segment_s": seg_s, "batch": batch, "workers": workers, "steps": trainer.global_step, **s,
           "audio_s_per_s": round(s["samples_per_s"] * seg_s, 1),
           "loss_first10pct": round(sum(losses[:k]) / k, 4), "loss_last10pct": round(sum(losses[-k:]) / k, 4)}
    if torch.cuda.is_available():
        rec["peak_gb"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
    for i in range(0, len(losses), 50):
        log({"e2e_step": i + 1, "loss": round(losses[i], 4)})
    del trainer, module
    free()
    return rec


# ------------------------------------------------------------------ 5. estimate

def nearest(best: dict, mode: str, seg: float):
    cands = [r for (m, s), r in best.items() if m == mode]
    if not cands:
        return None
    fit = [r for r in cands if r["segment_s"] >= seg]
    return min(fit, key=lambda r: r["segment_s"]) if fit else max(cands, key=lambda r: r["segment_s"])


def estimate(pilot: dict, phase2: dict, workers: int) -> dict:
    best = {(r["mode"], r["segment_s"]): r for r in pilot["best"]}
    seg, gb, gpus = phase2["segment_s"], phase2["global_batch"], phase2["gpus"]
    per_gpu = math.ceil(gb / gpus)
    sim = pilot.get("sim", {}).get("audio_s_per_s_per_worker")  # simulator cost ~ audio length
    workers = max(1, workers)  # 0 workers = the main process
    phases, total = {}, 0.0
    for ph, steps in phase2["steps"].items():
        mode = "head_only" if ph == "A" else "full"
        r = nearest(best, mode, seg)
        if r is None:
            phases[ph] = {"error": f"no fitting {mode} probe"}
            continue
        # throughput in audio-seconds/s at the probed segment, applied to the planned segment length
        model_rate = r["audio_s_per_s"] / seg  # samples/s per GPU
        data_rate = sim * workers / seg if sim else float("inf")
        rate = min(model_rate, data_rate)
        accum = math.ceil(per_gpu / max(1, int(r["batch"] * r["segment_s"] / seg)))
        hours = steps * gb / (rate * gpus) / 3600
        phases[ph] = {"mode": mode, "probe": f"{r['segment_s']} s x {r['batch']}", "samples_per_s_per_gpu": round(rate, 2),
                      "bound": "data" if data_rate < model_rate else "model", "grad_accum": accum,
                      "wall_hours": round(hours, 1), "gpu_days": round(hours * gpus / 24, 2)}
        total += hours * gpus / 24
    return {"assumptions": phase2, "workers_per_gpu": workers, "phases": phases, "total_gpu_days": round(total, 2),
            "total_wall_days": round(total / gpus, 2)}


# ------------------------------------------------------------------ report

def table(rows, cols):
    head = "| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n"
    return head + "".join("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |\n" for r in rows)


def write_md(pilot: dict, path: Path, dry: bool) -> None:
    est, e2e, sim = pilot.get("estimate", {}), pilot.get("e2e", {}), pilot.get("sim", {})
    lines = ["# GPU pilot (phase 1 task 6)", ""]
    if dry:
        lines += ["**DRY RUN on CPU with a tiny random model: these numbers mean nothing.**", ""]
    lines += [f"Run {pilot['date']} on `{pilot['device_name']}` (torch {pilot['torch']}, "
              f"lightning {pilot.get('lightning', '?')}), config "
              f"`{pilot['config']}`, git `{pilot['git']}`.", "",
              "## Model", "", "```json", json.dumps(pilot["model"], indent=2, default=str)[:3000], "```", "",
              "## Largest batch that fits, per segment length", "",
              "Lightning `Trainer.fit` of the CleanerModule: bf16-mixed, gradient checkpointing, AdamW, gradient "
              "clipping, random input. `full` = all weights train "
              "(phase C, worst case); `head_only` = phase A.", "",
              table(pilot["best"], ["mode", "segment_s", "batch", "peak_gb", "reserved_gb", "step_s",
                                    "samples_per_s", "audio_s_per_s"]),
              "All probes (including out-of-memory):", "",
              table(pilot["sweep"], ["mode", "segment_s", "batch", "ok", "peak_gb", "samples_per_s"]),
              "## Simulator throughput", "",
              f"One worker: {sim.get('pairs_per_s_per_worker')} pairs/s of {sim.get('segment_s')} s "
              f"({sim.get('audio_s_per_s_per_worker')} audio-s/s). With {est.get('workers_per_gpu')} workers per GPU: "
              f"~{round((sim.get('pairs_per_s_per_worker') or 0) * (est.get('workers_per_gpu') or 0), 1)} pairs/s.", "",
              "## End-to-end training on simulator output", "",
              table([e2e], ["segment_s", "batch", "workers", "steps", "seconds", "samples_per_s", "audio_s_per_s",
                            "data_wait_frac", "peak_gb", "loss_first10pct", "loss_last10pct"]) if e2e else "(skipped)", "",
              "`data_wait_frac` > 0.1 means the GPU waits for the simulator: add workers or cache pairs.", "",
              "## Estimated GPU-days for the phase 2 cleaner", "",
              "Assumptions (from `pilot.phase2` in the config; not decided anywhere, edit and re-run with "
              "`--estimate-only`):", "", "```json", json.dumps(est.get("assumptions", {}), indent=2), "```", "",
              table([{"phase": k, **v} for k, v in est.get("phases", {}).items()],
                    ["phase", "mode", "probe", "samples_per_s_per_gpu", "bound", "grad_accum", "wall_hours", "gpu_days"]),
              f"**Total: {est.get('total_gpu_days')} GPU-days** "
              f"(~{est.get('total_wall_days')} days wall-clock on {est.get('assumptions', {}).get('gpus')} GPUs). "
              "Excludes validation, restarts, ablations and the GAN polisher.", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines))


def git_rev() -> str:
    import subprocess
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:
        return "unknown"


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("config")
    p.add_argument("overrides", nargs="*")
    p.add_argument("--dry-run", action="store_true", help="CPU, tiny random model, synthetic data")
    p.add_argument("--synthetic", action="store_true", help="synthetic simulator ingredients (no data)")
    p.add_argument("--estimate-only", action="store_true", help="recompute the estimate from pilot.json")
    p.add_argument("--skip-e2e", action="store_true")
    p.add_argument("--md", help="report path (default docs/pilot.md; dry runs: outputs/<name>_dryrun/pilot.md)")
    args = p.parse_intermixed_args(argv)

    cfg = load_config(args.config, args.overrides)
    synthetic = args.synthetic or args.dry_run
    if args.dry_run:
        deep_update(cfg, json.loads(json.dumps(DRY_RUN)))
        cfg["name"] += "_dryrun"
        cfg["paths"]["outputs"] += "_dryrun"
    out = Path(cfg["paths"]["outputs"])
    out.mkdir(parents=True, exist_ok=True)
    md = Path(args.md) if args.md else (out / "pilot.md" if args.dry_run else ROOT / "docs" / "pilot.md")
    pj = out / "pilot.json"
    pc = cfg["pilot"]
    workers = cfg["train"].get("num_workers", 0)

    if args.estimate_only:
        pilot = json.loads(pj.read_text())
        pilot["estimate"] = estimate(pilot, pc["phase2"], workers)
        pj.write_text(json.dumps(pilot, indent=2))
        write_md(pilot, md, args.dry_run)
        print(json.dumps(pilot["estimate"], indent=2))
        return 0

    quiet_lightning()
    L.seed_everything(cfg["seed"], verbose=False)
    if not torch.cuda.is_available() and not args.dry_run:
        print("no CUDA device: the pilot needs a GPU (use --dry-run to test the script on CPU)", file=sys.stderr)
        return 2
    log_f = open(out / "pilot.jsonl", "a")

    def log(rec):
        print(json.dumps(rec), flush=True)
        log_f.write(json.dumps(rec) + "\n")

    model, report = load_model(cfg)
    log({"model": report})
    pilot = {"date": time.strftime("%Y-%m-%d %H:%M"), "config": cfg["meta"]["config_path"], "git": git_rev(),
             "device_name": torch.cuda.get_device_name() if torch.cuda.is_available() else platform.processor() or "cpu",
             "torch": torch.__version__, "lightning": L.__version__, "model": report}

    pilot["sweep"] = sweep(model, cfg, log)
    pilot["best"] = sorted(best_per_segment(pilot["sweep"]).values(), key=lambda r: (r["mode"], r["segment_s"]))
    pilot["sim"] = sim_throughput(cfg, synthetic, pc["sim_seconds"])
    log({"sim": pilot["sim"]})
    pj.write_text(json.dumps(pilot, indent=2))

    if not args.skip_e2e:
        pick = nearest(best_per_segment(pilot["sweep"]), "full", pc["phase2"]["segment_s"])
        if pick:
            batch = max(1, min(pick["batch"], math.ceil(pc["phase2"]["global_batch"] / pc["phase2"]["gpus"])))
            pilot["e2e"] = end_to_end(model, cfg, pick["segment_s"], batch, pc["e2e_minutes"], synthetic, log)
            log({"e2e": pilot["e2e"]})
    pilot["estimate"] = estimate(pilot, pc["phase2"], workers)
    pj.write_text(json.dumps(pilot, indent=2))
    write_md(pilot, md, args.dry_run)
    if not args.dry_run:
        from studio_sound.train.train import log_experiment
        full = [r for r in pilot["best"] if r["mode"] == "full"]
        top = max(full, key=lambda r: r["segment_s"]) if full else {}
        log_experiment(cfg, {"longest_full_segment_s": top.get("segment_s"), "batch": top.get("batch"),
                             "peak_gb": top.get("peak_gb"), "phase2_gpu_days": pilot["estimate"]["total_gpu_days"]},
                       "GPU pilot, details in docs/pilot.md" + (" (synthetic ingredients)" if synthetic else ""))
    print(f"wrote {pj} and {md}")
    print(json.dumps(pilot["estimate"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
