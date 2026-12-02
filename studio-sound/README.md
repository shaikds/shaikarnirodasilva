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
