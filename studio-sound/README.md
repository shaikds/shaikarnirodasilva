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
