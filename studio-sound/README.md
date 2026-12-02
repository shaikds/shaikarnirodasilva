# Studio Sound

Turns a noisy phone recording of one instrument into a clean, studio-like recording without changing the performance. Research / non-commercial.

Build brief: [`CLAUDE.md`](CLAUDE.md). Background: [`docs/`](docs/).

```bash
pip install -e ".[dev]"
export STUDIO_DATA=/path/to/datasets      # defaults to ./data
pytest
python -m studio_sound.config configs/experiments/smoke.yaml train.steps=10   # print resolved config
```

Layout: `studio_sound/{data,sim,models,train,eval}`, `configs/` (one YAML per experiment, inheriting `configs/base.yaml`), `scripts/`, `tests/`, `docs/`. Audio is never committed; `data/manifests/*.csv` is.

## Data (cluster only)

Datasets are downloaded on the cluster, never in a cloud session (the download command refuses there).

```bash
export STUDIO_DATA=/big/storage
bash scripts/cluster_task2.sh                     # phase 1 sets under 50 GB + manifests
python -m studio_sound.data.download --list       # everything the project knows about
python -m studio_sound.data.manifest NAME          # rebuild one manifest
```

Licenses: [`docs/LICENSES.md`](docs/LICENSES.md), generated from `studio_sound/data/registry.py`.

## Cluster runbook (phase 1)

Run in this order on the cluster; each writes into `docs/` or `outputs/`. Ask the project owner before long jobs.

| Step | Command | Time |
| --- | --- | --- |
| Data + manifests (task 2) | `bash scripts/cluster_task2.sh` | downloads |
| Simulated room-IR bank | `python scripts/make_pra_rirs.py --n 3000` | ~1 h CPU |
| 50 pairs for the listening check (task 3) | `python scripts/export_sim_review.py` → `outputs/sim_review/` | minutes |
| Recalibrate the note-change checker on real stems (task 4) | `python -m studio_sound.eval.calibrate --n 300` | ~1 h CPU |
| 16 kHz reproduction (task 5, **long: ask first**) | `bash scripts/run_repro.sh denoise` (then `dereverb`, `both`) | ~1–2 GPU-days each |
| GPU pilot (task 6) | `bash scripts/gpu_pilot.sh` → `docs/pilot.md` | ~1 h, one 4090 |

Training on CPU (smoke test only): `python -m studio_sound.train.train configs/experiments/smoke.yaml --synthetic`.
