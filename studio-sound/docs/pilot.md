# GPU pilot (phase 1 task 6)

**Not run yet.** The pilot needs an RTX 4090 and the BS-RoFormer-SW checkpoint, both on the
cluster only. Running `bash scripts/gpu_pilot.sh` there replaces this file with the measured numbers.

| Number | Value |
| --- | --- |
| Peak memory (full fine-tune, largest fitting batch) | to be filled on the cluster |
| Samples/second | to be filled on the cluster |
| Largest segment length and batch that fit in 24 GB | to be filled on the cluster |
| Simulator pairs/second per data worker | to be filled on the cluster |
| Estimated GPU-days for the phase 2 cleaner | to be filled on the cluster |

## How to run (about one hour, one GPU)

```bash
export STUDIO_DATA=/path/to/datasets
python -m studio_sound.data.download bs_roformer_sw     # ~0.7 GB, cluster only
bash scripts/gpu_pilot.sh                               # SYNTHETIC=1 if the noise/RIR manifests aren't built yet
git add docs/pilot.md docs/experiments.md && git commit -m "GPU pilot results" && git push
```

What it does (`scripts/gpu_pilot.py`, config `configs/experiments/gpu_pilot.yaml`):

1. Prints what the checkpoint contains: architecture read from the weight shapes, STFT
   settings from the YAML next to it, dropped separator heads.
2. Loads the backbone, adds the new zero-initialised direct head (starts as identity).
3. For segment lengths 3/6/8/10/12 s, in full fine-tuning (phase C, worst-case memory) and
   head-only (phase A) mode: doubles the batch until out-of-memory, then tries the midpoint.
   Each probe is a short Lightning `Trainer.fit` of the project's CleanerModule (bf16-mixed,
   gradient checkpointing, AdamW, gradient clipping). Records peak memory and samples/second.
4. Measures damage-simulator speed (pairs/second per data worker) on the real pools.
5. Trains for 20 minutes on simulator output at the chosen setting with the same
   LightningModule + DataModule as phase 2 (loss must fall; reports how long the GPU waits for data).
6. Estimates GPU-days for the phase 2 cleaner from the `pilot.phase2` assumptions
   (phases A/B/C = 10k/50k/100k steps, global batch 32 × 6 s, 4 GPUs). These step counts
   are placeholders, not decisions; change them and re-run with `--estimate-only`.

The script was tested on CPU only (`--dry-run`, tiny random model, fake checkpoint).
