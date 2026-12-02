"""Phase 1 task 6: GPU pilot. Measures what phase 2 training will cost on one RTX 4090.

    python scripts/gpu_pilot.py configs/experiments/gpu_pilot.yaml           # on the cluster
    python scripts/gpu_pilot.py configs/experiments/gpu_pilot.yaml --dry-run  # CPU, tiny random model
    python scripts/gpu_pilot.py configs/experiments/gpu_pilot.yaml --estimate-only  # re-plan from pilot.json

Steps
1. Load BS-RoFormer-SW (architecture + STFT from the checkpoint), new direct head (identity at init).
2. Memory/speed sweep: for each segment length and mode (full = phase C, head_only = phase A),
   double the batch until out-of-memory, then try the midpoint. bf16 + gradient checkpointing.
   Random input (speed of the model alone).
3. Simulator throughput: pairs/s from one data worker on the real pools.
4. End-to-end: real training on simulator output at the chosen setting for ``e2e_minutes``.
5. GPU-days estimate for the phase 2 cleaner from the ``pilot.phase2`` assumptions.

Writes outputs/<name>/pilot.json and docs/pilot.md (dry runs write outputs/<name>_dryrun/ only).
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import platform
import sys
import time
from pathlib import Path

import torch
from torch.utils.data import DataLoader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from studio_sound.config import load_config  # noqa: E402
from studio_sound.models.bs_roformer import build_model  # noqa: E402
from studio_sound.train.data import SimulatedPairs, worker_init  # noqa: E402
from studio_sound.train.losses import RestorationLoss  # noqa: E402
from studio_sound.utils import data_root, get_device, seed_everything  # noqa: E402

BACKBONE = ("band_split.", "layers.", "final_norm.")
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
    model.cfg.grad_checkpointing = bool(cfg["train"].get("grad_checkpointing", True))
    report["params_M"] = round(sum(p.numel() for p in model.parameters()) / 1e6, 2)
    return model, report


def set_mode(model, mode: str) -> list:
    for name, p in model.named_parameters():
        p.requires_grad_(not (mode == "head_only" and name.startswith(BACKBONE)))
    return [p for p in model.parameters() if p.requires_grad]


def sync(device):
    if device.type == "cuda":
        torch.cuda.synchronize(device)


def free(device):
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()


def autocast(device, cfg):
    on = device.type == "cuda" and cfg["train"].get("precision") == "bf16"
    return torch.autocast(device.type, dtype=torch.bfloat16, enabled=on)


def is_oom(e: BaseException) -> bool:
    return isinstance(e, torch.OutOfMemoryError) or "out of memory" in str(e).lower()


# ------------------------------------------------------------------ 2. sweep

def probe(model, mode, seg_s, batch, cfg, device, steps) -> dict:
    sr = cfg["audio"]["sample_rate"]
    n = int(round(seg_s * sr))
    rec = {"mode": mode, "segment_s": seg_s, "batch": batch}
    opt = None
    try:
        params = set_mode(model, mode)
        opt = torch.optim.AdamW(params, lr=1e-5)
        loss_fn = RestorationLoss(**cfg["train"].get("loss", {})).to(device)
        x = 0.1 * torch.randn(batch, n, device=device)
        if device.type == "cuda":
            torch.cuda.reset_peak_memory_stats(device)

        def step():
            with autocast(device, cfg):
                y = model(x)
            loss, _ = loss_fn(y.float(), x)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()

        for _ in range(2):
            step()
        sync(device)
        t = time.perf_counter()
        for _ in range(steps):
            step()
        sync(device)
        dt = (time.perf_counter() - t) / steps
        rec.update(ok=True, step_s=round(dt, 4), samples_per_s=round(batch / dt, 2),
                   audio_s_per_s=round(batch * seg_s / dt, 1))
        if device.type == "cuda":
            rec["peak_gb"] = round(torch.cuda.max_memory_allocated(device) / 2**30, 2)
            rec["reserved_gb"] = round(torch.cuda.max_memory_reserved(device) / 2**30, 2)
    except (RuntimeError, torch.OutOfMemoryError) as e:
        if not is_oom(e):
            raise
        rec.update(ok=False, error="OOM")
    finally:
        del opt
        model.zero_grad(set_to_none=True)
        free(device)
    return rec


def sweep(model, cfg, device, log) -> list[dict]:
    pc = cfg["pilot"]
    out = []
    for mode in pc.get("modes", ["full", "head_only"]):
        for seg in pc["segments_s"]:
            b, last_ok, first_bad = 1, 0, None
            while b <= pc["max_batch"]:
                r = probe(model, mode, seg, b, cfg, device, pc["probe_steps"])
                out.append(r)
                log(r)
                if not r["ok"]:
                    first_bad = b
                    break
                last_ok, b = b, b * 2
            if last_ok and first_bad and first_bad - last_ok > 1:
                mid = (last_ok + first_bad) // 2
                r = probe(model, mode, seg, mid, cfg, device, pc["probe_steps"])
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

def end_to_end(model, cfg, device, seg_s, batch, minutes, synthetic, log) -> dict:
    cfg = json.loads(json.dumps(cfg))
    cfg["audio"]["segment_seconds"] = seg_s
    workers = cfg["train"].get("num_workers", 0)
    ds = SimulatedPairs(cfg, data_root(), "train", length=10**7, seed=cfg["seed"], synthetic=synthetic)
    loader = DataLoader(ds, batch_size=batch, num_workers=workers, worker_init_fn=worker_init,
                        pin_memory=device.type == "cuda", drop_last=True, persistent_workers=False,
                        prefetch_factor=4 if workers else None)
    params = set_mode(model, "full")
    opt = torch.optim.AdamW(params, lr=cfg["train"]["lr"], betas=(0.9, 0.99))
    loss_fn = RestorationLoss(**cfg["train"].get("loss", {})).to(device)
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)
    losses, wait, steps, t0 = [], 0.0, 0, time.perf_counter()
    tw = time.perf_counter()
    for deg, tgt in loader:
        wait += time.perf_counter() - tw
        deg, tgt = deg.to(device, non_blocking=True), tgt.to(device, non_blocking=True)
        with autocast(device, cfg):
            pred = model(deg)
        loss, _ = loss_fn(pred.float(), tgt)
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(params, cfg["train"].get("grad_clip", 5.0))
        opt.step()
        steps += 1
        losses.append(loss.item())
        if steps % 50 == 0 or steps == 1:
            log({"e2e_step": steps, "loss": round(losses[-1], 4)})
        sync(device)
        tw = time.perf_counter()
        if tw - t0 > minutes * 60:
            break
    el = time.perf_counter() - t0
    k = max(1, len(losses) // 10)
    rec = {"segment_s": seg_s, "batch": batch, "workers": workers, "steps": steps, "seconds": round(el, 1),
           "samples_per_s": round(steps * batch / el, 2), "audio_s_per_s": round(steps * batch * seg_s / el, 1),
           "data_wait_frac": round(wait / el, 3),
           "loss_first10pct": round(sum(losses[:k]) / k, 4), "loss_last10pct": round(sum(losses[-k:]) / k, 4)}
    if device.type == "cuda":
        rec["peak_gb"] = round(torch.cuda.max_memory_allocated(device) / 2**30, 2)
    del opt
    free(device)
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
    lines += [f"Run {pilot['date']} on `{pilot['device_name']}` (torch {pilot['torch']}), config "
              f"`{pilot['config']}`, git `{pilot['git']}`.", "",
              "## Model", "", "```json", json.dumps(pilot["model"], indent=2, default=str)[:3000], "```", "",
              "## Largest batch that fits, per segment length", "",
              "bf16 autocast + gradient checkpointing, AdamW, random input. `full` = all weights train "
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

    seed_everything(cfg["seed"])
    device = get_device(cfg.get("device", "auto"))
    if device.type != "cuda" and not args.dry_run:
        print("no CUDA device: the pilot needs a GPU (use --dry-run to test the script on CPU)", file=sys.stderr)
        return 2
    log_f = open(out / "pilot.jsonl", "a")

    def log(rec):
        print(json.dumps(rec), flush=True)
        log_f.write(json.dumps(rec) + "\n")

    model, report = load_model(cfg)
    model.to(device).train()
    log({"model": report})
    pilot = {"date": time.strftime("%Y-%m-%d %H:%M"), "config": cfg["meta"]["config_path"], "git": git_rev(),
             "device_name": torch.cuda.get_device_name(device) if device.type == "cuda" else platform.processor() or "cpu",
             "torch": torch.__version__, "model": report}

    pilot["sweep"] = sweep(model, cfg, device, log)
    pilot["best"] = sorted(best_per_segment(pilot["sweep"]).values(), key=lambda r: (r["mode"], r["segment_s"]))
    pilot["sim"] = sim_throughput(cfg, synthetic, pc["sim_seconds"])
    log({"sim": pilot["sim"]})
    pj.write_text(json.dumps(pilot, indent=2))

    if not args.skip_e2e:
        pick = nearest(best_per_segment(pilot["sweep"]), "full", pc["phase2"]["segment_s"])
        if pick:
            batch = max(1, min(pick["batch"], math.ceil(pc["phase2"]["global_batch"] / pc["phase2"]["gpus"])))
            pilot["e2e"] = end_to_end(model, cfg, device, pick["segment_s"], batch, pc["e2e_minutes"], synthetic, log)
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
