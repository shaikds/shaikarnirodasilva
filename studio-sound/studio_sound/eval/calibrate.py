"""Calibrate the note-change checker's thresholds.

    python -m studio_sound.eval.calibrate --synthetic --n 200            # no data (cloud)
    python -m studio_sound.eval.calibrate --config configs/experiments/sim_review.yaml --n 300   # real stems (cluster)

Faithful pairs: input = lightly degraded clip, output = its clean original (same notes).
Each evidence score gets a scale (the 2nd-highest faithful value; the lag scale is fixed at 6 ms), the clip score is
the largest scaled evidence, and the threshold is the 99th percentile of the faithful clip scores x margin. Then
altered pairs (one region pitch-shifted, moved, deleted or with an added note, or the whole clip shifted) check that
real note changes are caught; the detection rate per alteration is reported.
Writes configs/eval/note_check.yaml.
"""

from __future__ import annotations

import argparse
import copy
import datetime as dt
import sys
from pathlib import Path

import numpy as np
import yaml

from studio_sound.config import load_config
from studio_sound.eval.notecheck import DEFAULT_THRESHOLDS, FEATURES, THRESHOLD_FILE, NoteScores, compare
from studio_sound.sim import dsp
from studio_sound.sim.pools import build_pools
from studio_sound.sim.simulator import DamageSimulator
from studio_sound.utils import data_root

ROOT = Path(__file__).resolve().parents[2]

LIGHT = {  # "lightly degraded": same notes, audible but mild damage
    "noise": {"prob": 1.0, "snr_db": [15.0, 35.0], "second_noise_prob": 0.0},
    "room": {"prob": 0.5},
    "mic": {"prob": 0.7},
    "phone": {"prob": 0.7, "clipping": {"prob": 0.0}, "noise_suppression": {"prob": 0.0},
              "codec": {"prob": 0.5, "aac_kbps": [96, 128], "opus_kbps": [64]}},
}


def _merge(d, o):
    for k, v in o.items():
        if isinstance(v, dict):
            _merge(d.setdefault(k, {}), v)
        else:
            d[k] = v


def _fade(n, sr, ms=10):
    k = max(1, int(ms * sr / 1000))
    w = np.ones(n)
    w[:k], w[-k:] = np.linspace(0, 1, k), np.linspace(1, 0, k)
    return w


def _active_region(x, sr, rng, seconds):
    n = int(seconds * sr)
    frames = dsp.active_frames(x, sr)
    hop = int(0.05 * sr)
    cands = [i * hop for i in np.flatnonzero(frames) if i * hop + n < len(x)]
    s = int(rng.choice(cands)) if cands else int(rng.integers(0, max(1, len(x) - n)))
    return s, s + n


def alter(x: np.ndarray, sr: int, kind: str, rng) -> np.ndarray:
    """Make a note-level change to a clean clip."""
    y = x.copy()
    if kind == "pitch":  # one region up/down 1-2 semitones
        import torch
        import torchaudio.functional as AF
        s, e = _active_region(x, sr, rng, float(rng.uniform(1.0, 2.0)))
        steps = int(rng.choice([-2, -1, 1, 2]))
        shifted = AF.pitch_shift(torch.from_numpy(x[s:e].copy()), sr, steps).numpy()
        w = _fade(e - s, sr)
        y[s:e] = x[s:e] * (1 - w) + shifted[: e - s] * w
    elif kind == "move":  # one region played 60-120 ms late
        s, e = _active_region(x, sr, rng, float(rng.uniform(1.0, 2.0)))
        d = int(rng.uniform(0.06, 0.12) * sr)
        seg = x[s:e] * _fade(e - s, sr)
        y[s:e] *= 1 - _fade(e - s, sr)
        y[s + d: min(len(y), e + d)] += seg[: len(y) - s - d]
    elif kind == "delete":  # one region muted
        s, e = _active_region(x, sr, rng, float(rng.uniform(0.4, 1.0)))
        y[s:e] *= 1 - _fade(e - s, sr)
    elif kind == "add":  # an extra note: a copy of one region 3-7 semitones up, 6 dB quieter
        import torch
        import torchaudio.functional as AF
        s, e = _active_region(x, sr, rng, float(rng.uniform(0.5, 1.0)))
        extra = AF.pitch_shift(torch.from_numpy(x[s:e].copy()), sr, int(rng.choice([3, 4, 5, 7]))).numpy()
        y[s:e] += 0.5 * extra[: e - s] * _fade(e - s, sr)
    elif kind == "shift":  # whole clip 30-60 ms late
        d = int(rng.uniform(0.03, 0.06) * sr)
        y = np.concatenate([np.zeros(d, x.dtype), x[:-d]])
    else:
        raise ValueError(kind)
    return y.astype(np.float32)


def calibrate(cfg: dict, n: int, synthetic: bool, margin: float = 1.0, seed: int = 0, quiet=False) -> dict:
    cfg = copy.deepcopy(cfg)
    _merge(cfg["sim"], LIGHT)
    cfg["sim"]["output"]["target_level"] = "canonical"
    sim = DamageSimulator(cfg, build_pools(cfg, data_root(), "val", synthetic=synthetic), seed=seed)
    sr = cfg["audio"]["sample_rate"]
    rng = np.random.default_rng(seed)
    faithful: list[NoteScores] = []
    altered: dict[str, list[NoteScores]] = {k: [] for k in ("pitch", "move", "delete", "add", "shift")}
    for i in range(n):
        ex = sim.sample(i)
        faithful.append(compare(ex["degraded"], ex["target"], sr))
        kind = list(altered)[i % len(altered)]
        altered[kind].append(compare(ex["degraded"], alter(ex["target"], sr, kind, rng), sr))
        if not quiet and (i + 1) % 25 == 0:
            print(f"  {i + 1}/{n}", file=sys.stderr)

    raw = {"lag": np.array([s.lag_ms for s in faithful]),
           **{k: np.array([getattr(s, k) for s in faithful]) for k in FEATURES[1:]}}
    scales = dict(DEFAULT_THRESHOLDS["scales"])
    for k in FEATURES[1:]:  # 2nd-highest faithful value (the highest if there are very few pairs)
        v = np.sort(raw[k])
        scales[k] = round(float(v[-2] if len(v) >= 20 else v[-1]) or scales[k], 4)
    thr = {"score": 1.0, "scales": scales}
    scores = np.array([s.score(thr) for s in faithful])
    thr["score"] = round(float(np.percentile(scores, 99) * margin), 3)
    detect = {k: round(float(np.mean([bool(s.flags(thr)) for s in v])), 3) for k, v in altered.items() if v}
    false_flags = round(float(np.mean([bool(s.flags(thr)) for s in faithful])), 4)
    report = {
        "thresholds": thr,
        "calibration": {
            "date": dt.date.today().isoformat(), "source": "synthetic" if synthetic else "real stems",
            "n_pairs": n, "margin_over_p99": margin, "faithful_false_flag_rate": false_flags,
            "detection_rate": detect,
            "faithful_p99": {k: round(float(np.percentile(v, 99)), 4) for k, v in raw.items()},
        },
    }
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--config", default=str(ROOT / "configs/experiments/sim_review.yaml"))
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--seconds", type=float, default=10.0)
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--out", type=Path, default=THRESHOLD_FILE)
    args = p.parse_args(argv)
    cfg = load_config(args.config, [f"audio.segment_seconds={args.seconds}"])
    rep = calibrate(cfg, args.n, args.synthetic)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    header = "# Note-change checker thresholds. Written by `python -m studio_sound.eval.calibrate`.\n"
    args.out.write_text(header + yaml.safe_dump(rep, sort_keys=False))
    print(yaml.safe_dump(rep, sort_keys=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
