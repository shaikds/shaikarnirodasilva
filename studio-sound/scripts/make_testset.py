"""Write a fixed simulated test set (degraded/ and clean/) for an experiment config.

    python scripts/make_testset.py configs/experiments/repro_16k_denoise.yaml --n 1000 --split test

Same seed → same set, so every model is scored on identical clips.
"""

import argparse
import sys
from pathlib import Path

import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio_sound.config import load_config  # noqa: E402
from studio_sound.train.data import SimulatedPairs  # noqa: E402
from studio_sound.utils import data_root  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("config")
    p.add_argument("overrides", nargs="*")
    p.add_argument("--n", type=int, default=1000)
    p.add_argument("--split", default="test")
    p.add_argument("--out", type=Path)
    p.add_argument("--seed", type=int, default=777)
    p.add_argument("--synthetic", action="store_true")
    args = p.parse_intermixed_args(argv)
    cfg = load_config(args.config, args.overrides)
    out = args.out or Path(cfg["paths"]["outputs"]) / f"testset_{args.split}"
    (out / "degraded").mkdir(parents=True, exist_ok=True)
    (out / "clean").mkdir(parents=True, exist_ok=True)
    ds = SimulatedPairs(cfg, data_root(), args.split, args.n, seed=args.seed, synthetic=args.synthetic)
    sr = cfg["audio"]["sample_rate"]
    for i in range(args.n):
        deg, tgt = ds[i]
        sf.write(out / "degraded" / f"{i:05d}_degraded.wav", deg.numpy(), sr, subtype="FLOAT")
        sf.write(out / "clean" / f"{i:05d}_target.wav", tgt.numpy(), sr, subtype="FLOAT")
    print(f"wrote {args.n} pairs to {out}")


if __name__ == "__main__":
    main()
