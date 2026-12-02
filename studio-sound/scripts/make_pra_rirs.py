"""Generate a bank of simulated shoebox room IRs (CPU job; no download).

    python scripts/make_pra_rirs.py --n 3000 --workers 16
    python -m studio_sound.data.manifest pra_rir

Writes $STUDIO_DATA/pra_rir/raw/pra_NNNNN.wav (float, 44.1 kHz) + rooms.csv
with dimensions, distance and measured RT60.
"""

import argparse
import csv
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from studio_sound.sim.pools import PraRirPool  # noqa: E402
from studio_sound.utils import data_root  # noqa: E402


def one(args):
    i, sr, out, seed, cap = args
    h, meta = PraRirPool(sr, max_order_cap=cap).item(np.random.default_rng([seed, i]))
    path = out / f"pra_{i:05d}.wav"
    sf.write(path, h / (np.max(np.abs(h)) + 1e-12), sr, subtype="FLOAT")
    return {"file": path.name, **dict(kv.split("=") for kv in meta["label"].split(","))}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=3000)
    p.add_argument("--sr", type=int, default=44100)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--max-order-cap", type=int, default=150)
    p.add_argument("--root", type=Path, default=None)
    args = p.parse_intermixed_args(argv)
    out = (args.root or data_root()) / "pra_rir" / "raw"
    out.mkdir(parents=True, exist_ok=True)
    jobs = [(i, args.sr, out, args.seed, args.max_order_cap) for i in range(args.n)]
    with ProcessPoolExecutor(args.workers) as ex:
        rows = list(ex.map(one, jobs, chunksize=4))
    with open(out / "rooms.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} RIRs to {out}")


if __name__ == "__main__":
    main()
