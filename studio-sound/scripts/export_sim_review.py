"""Export (degraded, target) pairs for the human listening check (task 3).

On the cluster (real data, from the manifests):
    python scripts/export_sim_review.py configs/experiments/sim_review.yaml

Without data (synthetic tones and noise; only for checking the code runs):
    python scripts/export_sim_review.py configs/experiments/sim_review.yaml --synthetic --n 5

Writes outputs/sim_review/NNN_degraded.wav, NNN_target.wav and params.csv.
"""

import argparse
import csv
import sys
import time
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio_sound.config import load_config  # noqa: E402
from studio_sound.sim.pools import build_pools  # noqa: E402
from studio_sound.sim.simulator import DamageSimulator  # noqa: E402
from studio_sound.utils import data_root, seed_everything  # noqa: E402


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("config")
    p.add_argument("overrides", nargs="*")
    p.add_argument("--n", type=int, default=50)
    p.add_argument("--out", type=Path, default=Path("outputs/sim_review"))
    p.add_argument("--split", default="val", help="manifest split to draw ingredients from")
    p.add_argument("--synthetic", action="store_true", help="synthetic ingredients (no data needed)")
    args = p.parse_intermixed_args(argv)

    cfg = load_config(args.config, args.overrides)
    seed_everything(cfg["seed"])
    pools = build_pools(cfg, data_root(), args.split, synthetic=args.synthetic)
    sim = DamageSimulator(cfg, pools, seed=cfg["seed"])
    sr = cfg["audio"]["sample_rate"]
    args.out.mkdir(parents=True, exist_ok=True)
    rows, t0 = [], time.time()
    for i in range(args.n):
        ex = sim.sample(i)
        sf.write(args.out / f"{i:03d}_degraded.wav", ex["degraded"], sr, subtype="PCM_24")
        sf.write(args.out / f"{i:03d}_target.wav", ex["target"], sr, subtype="PCM_24")
        rows.append({"id": f"{i:03d}", **ex["params"]})
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(args.out / "params.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    dt = (time.time() - t0) / max(1, args.n)
    print(f"wrote {args.n} pairs to {args.out} ({dt:.2f} s per example on one CPU core)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
