# GPU pilot (phase 1 task 6)

Run 2026-12-11 01:36 on `NVIDIA GeForce RTX 4090` (torch 2.15.0+cu132, lightning 2.6.6), config `configs/experiments/gpu_pilot.yaml`, git `ded1fd4`.

## Model

```json
{
  "loaded_tensors": 427,
  "skipped_top_level": [
    "mask_estimators"
  ],
  "ignored_backbone_keys": [
    "layers.0.0.layers.0.0.rotary_embed.freqs",
    "layers.0.1.layers.0.0.rotary_embed.freqs",
    "layers.1.0.layers.0.0.rotary_embed.freqs",
    "layers.1.1.layers.0.0.rotary_embed.freqs",
    "layers.2.0.layers.0.0.rotary_embed.freqs",
    "layers.2.1.layers.0.0.rotary_embed.freqs",
    "layers.3.0.layers.0.0.rotary_embed.freqs",
    "layers.3.1.layers.0.0.rotary_embed.freqs",
    "layers.4.0.layers.0.0.rotary_embed.freqs",
    "layers.4.1.layers.0.0.rotary_embed.freqs"
  ],
  "n_ignored_backbone_keys": 24,
  "arch": {
    "dim": 256,
    "depth": 12,
    "time_transformer_depth": 1,
    "freq_transformer_depth": 1,
    "heads": 8,
    "dim_head": 64,
    "gated_attention": true,
    "ff_mult": 4,
    "audio_channels": 2,
    "freqs_per_bands": [
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      2,
      4,
      4,
      4,
      4,
      4,
      4,
      4,
      4,
      4,
      4,
      4,
      4,
      12,
      12,
      12,
      12,
      12,
      12,
      12,
      12,
      24,
      24,
      24,
      24,
      24,
      24,
      24,
      24,
      48,
      48,
      48,
      48,
      48,
      48,
      48,
      48,
      128,
      129
    ],
    "n_fft": 2048,
    "_heads_guessed": false
  },
  "stft": {
    "n_fft": 2048,
    "hop_length": 441,
    "win_length": 2048,
    "_source": "defaults (no YAML found: CHECK the checkpoint's hop length)"
  },
  "params_M": 46.89
}
```

## Largest batch that fits, per segment length

Lightning `Trainer.fit` of the CleanerModule: bf16-mixed, gradient checkpointing, AdamW, gradient clipping, random input. `full` = all weights train (phase C, worst case); `head_only` = phase A.

| mode | segment_s | batch | peak_gb | reserved_gb | step_s | samples_per_s | audio_s_per_s |
|---|---|---|---|---|---|---|---|
| full | 3 | 32 | 17.73 | 21.94 | 5.2841 | 6.06 | 18.2 |
| full | 6 | 16 | 17.69 | 21.92 | 5.3442 | 2.99 | 18.0 |
| full | 8 | 12 | 17.72 | 21.92 | 5.4525 | 2.2 | 17.6 |
| full | 10 | 8 | 14.83 | 18.36 | 4.5773 | 1.75 | 17.5 |
| full | 12 | 8 | 17.68 | 21.87 | 5.5885 | 1.43 | 17.2 |
| head_only | 3 | 32 | 16.25 | 20.37 | 4.892 | 6.54 | 19.6 |
| head_only | 6 | 16 | 16.21 | 20.36 | 4.9651 | 3.22 | 19.3 |
| head_only | 8 | 12 | 16.25 | 20.36 | 5.0771 | 2.36 | 18.9 |
| head_only | 10 | 12 | 20.21 | 22.63 | 6.3751 | 1.88 | 18.8 |
| head_only | 12 | 8 | 16.2 | 20.31 | 5.2108 | 1.54 | 18.4 |

All probes (including out-of-memory):

| mode | segment_s | batch | ok | peak_gb | samples_per_s |
|---|---|---|---|---|---|
| full | 3 | 1 | True | 1.16 | 3.87 |
| full | 3 | 2 | True | 1.69 | 5.92 |
| full | 3 | 4 | True | 2.75 | 5.72 |
| full | 3 | 8 | True | 4.9 | 5.88 |
| full | 3 | 16 | True | 9.18 | 6.0 |
| full | 3 | 32 | True | 17.73 | 6.06 |
| full | 3 | 64 | False |  |  |
| full | 3 | 48 | False |  |  |
| full | 6 | 1 | True | 1.74 | 2.96 |
| full | 6 | 2 | True | 2.75 | 2.84 |
| full | 6 | 4 | True | 4.89 | 2.91 |
| full | 6 | 8 | True | 9.17 | 2.97 |
| full | 6 | 16 | True | 17.69 | 2.99 |
| full | 6 | 32 | False |  |  |
| full | 6 | 24 | False |  |  |
| full | 8 | 1 | True | 2.09 | 2.16 |
| full | 8 | 2 | True | 3.46 | 2.11 |
| full | 8 | 4 | True | 6.31 | 2.16 |
| full | 8 | 8 | True | 12.0 | 2.19 |
| full | 8 | 16 | False |  |  |
| full | 8 | 12 | True | 17.72 | 2.2 |
| full | 10 | 1 | True | 2.4 | 1.67 |
| full | 10 | 2 | True | 4.19 | 1.69 |
| full | 10 | 4 | True | 7.73 | 1.73 |
| full | 10 | 8 | True | 14.83 | 1.75 |
| full | 10 | 16 | False |  |  |
| full | 10 | 12 | False |  |  |
| full | 12 | 1 | True | 2.8 | 1.36 |
| full | 12 | 2 | True | 4.89 | 1.39 |
| full | 12 | 4 | True | 9.15 | 1.42 |
| full | 12 | 8 | True | 17.68 | 1.43 |
| full | 12 | 16 | False |  |  |
| full | 12 | 12 | False |  |  |
| head_only | 3 | 1 | True | 0.95 | 4.79 |
| head_only | 3 | 2 | True | 1.4 | 6.83 |
| head_only | 3 | 4 | True | 2.39 | 6.34 |
| head_only | 3 | 8 | True | 4.37 | 6.4 |
| head_only | 3 | 16 | True | 8.33 | 6.5 |
| head_only | 3 | 32 | True | 16.25 | 6.54 |
| head_only | 3 | 64 | False |  |  |
| head_only | 3 | 48 | False |  |  |
| head_only | 6 | 1 | True | 1.44 | 3.35 |
| head_only | 6 | 2 | True | 2.38 | 3.13 |
| head_only | 6 | 4 | True | 4.37 | 3.16 |
| head_only | 6 | 8 | True | 8.32 | 3.2 |
| head_only | 6 | 16 | True | 16.21 | 3.22 |
| head_only | 6 | 32 | False |  |  |
| head_only | 6 | 24 | False |  |  |
| head_only | 8 | 1 | True | 1.77 | 2.39 |
| head_only | 8 | 2 | True | 3.04 | 2.3 |
| head_only | 8 | 4 | True | 5.67 | 2.33 |
| head_only | 8 | 8 | True | 10.94 | 2.36 |
| head_only | 8 | 16 | False |  |  |
| head_only | 8 | 12 | True | 16.25 | 2.36 |
| head_only | 10 | 1 | True | 2.05 | 1.82 |
| head_only | 10 | 2 | True | 3.71 | 1.83 |
| head_only | 10 | 4 | True | 6.99 | 1.86 |
| head_only | 10 | 8 | True | 13.57 | 1.88 |
| head_only | 10 | 16 | False |  |  |
| head_only | 10 | 12 | True | 20.21 | 1.88 |
| head_only | 12 | 1 | True | 2.38 | 1.49 |
| head_only | 12 | 2 | True | 4.36 | 1.5 |
| head_only | 12 | 4 | True | 8.3 | 1.53 |
| head_only | 12 | 8 | True | 16.2 | 1.54 |
| head_only | 12 | 16 | False |  |  |
| head_only | 12 | 12 | False |  |  |

## Simulator throughput

One worker: 2.712 pairs/s of 10.0 s (27.12 audio-s/s). With 8 workers per GPU: ~21.7 pairs/s.

## End-to-end training on simulator output

| segment_s | batch | workers | steps | seconds | samples_per_s | audio_s_per_s | data_wait_frac | peak_gb | loss_first10pct | loss_last10pct |
|---|---|---|---|---|---|---|---|---|---|---|
| 6 | 8 | 8 | 446 | 1203.5 | 2.96 | 17.8 | 0.005 | 9.17 | 3.0948 | 2.9826 |


`data_wait_frac` > 0.1 means the GPU waits for the simulator: add workers or cache pairs.

## Estimated GPU-days for the phase 2 cleaner

Assumptions (from `pilot.phase2` in the config; not decided anywhere, edit and re-run with `--estimate-only`):

```json
{
  "segment_s": 6,
  "global_batch": 32,
  "steps": {
    "A": 10000,
    "B": 50000,
    "C": 100000
  },
  "gpus": 4
}
```

| phase | mode | probe | samples_per_s_per_gpu | bound | grad_accum | wall_hours | gpu_days |
|---|---|---|---|---|---|---|---|
| A | head_only | 6 s x 16 | 3.22 | model | 1 | 6.9 | 1.15 |
| B | full | 6 s x 16 | 3.0 | model | 1 | 37.0 | 6.17 |
| C | full | 6 s x 16 | 3.0 | model | 1 | 74.1 | 12.35 |

**Total: 19.67 GPU-days** (~4.92 days wall-clock on 4 GPUs). Excludes validation, restarts, ablations and the GAN polisher.
