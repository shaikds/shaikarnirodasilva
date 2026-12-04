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

Step by step, from logging in to finished training: [`docs/CLUSTER.md`](docs/CLUSTER.md).
SLURM job files are in `scripts/slurm/` (cluster settings go in `scripts/slurm/env.sh`, copied from `env.example.sh`).

| Step | Command (from the `studio-sound` folder) | Booked time |
| --- | --- | --- |
| Data + manifests (task 2) | `bash scripts/cluster_task2.sh` (login node, in tmux) | 1–4 h |
| 16 kHz reproduction (task 5, **long: ask first**) | `sbatch scripts/slurm/repro.sbatch denoise` (then `dereverb`, `both`) | 24 h each |
| GPU pilot (task 6) | `sbatch scripts/slurm/pilot.sbatch` → `docs/pilot.md` | 3 h |
| Simulated room-IR bank | `sbatch scripts/slurm/cpu.sbatch python scripts/make_pra_rirs.py --n 3000 --workers 16` | 2 h |
| 50 pairs for the listening check (task 3) | `sbatch scripts/slurm/cpu.sbatch python scripts/export_sim_review.py configs/experiments/sim_review.yaml` | 1 h |
| Recalibrate the note-change checker (task 4) | `sbatch scripts/slurm/cpu.sbatch python -m studio_sound.eval.calibrate --n 300` | 1 h |

## Training and inference (PyTorch Lightning)

| Piece | Where |
| --- | --- |
| Network (plain `nn.Module`) | `studio_sound/models/bs_roformer.py`, pretrained loader `models/pretrained.py` |
| LightningModule: loss, AdamW + warmup/cosine, freeze / per-prefix LR, validation metrics, `predict_step` | `studio_sound/train/module.py` |
| LightningDataModule: simulator pairs, resumable sampler, fixed validation set | `studio_sound/train/data.py` |
| Callbacks: throughput / memory, JSON log lines, step timer | `studio_sound/train/callbacks.py` |
| Trainer setup and CLI | `studio_sound/train/train.py` |
| Inference with `Trainer.predict` | `studio_sound/infer.py` |

```bash
python -m studio_sound.train.train configs/experiments/smoke.yaml --synthetic    # CPU smoke test
python -m studio_sound.train.train CONFIG                                        # one GPU, bf16-mixed
python -m studio_sound.train.train CONFIG train.devices=4                        # DDP (or torchrun --nproc_per_node 4 -m ...)
python -m studio_sound.infer --ckpt outputs/NAME/ckpt_best.ckpt --in DIR --out DIR
```

Outputs in `outputs/<name>/`: `ckpt_last.ckpt`, `ckpt_best.ckpt` (Lightning checkpoints holding the config and exact architecture), `logs/version_N/metrics.csv` (one folder per start), `config.yaml`, `result.json`. Running the same command again resumes from `ckpt_last.ckpt` and continues with new simulator examples. Trainer options live under `train:` in the config (`devices`, `num_nodes`, `accumulate_grad_batches`, `precision`, `progress_bar`, `tensorboard`).
