# GPU pilot (phase 1 task 6)

Run 2026-12-05 18:37 on `NVIDIA GeForce RTX 4090` (torch 2.15.0+cu132, lightning 2.6.6), config `configs/experiments/gpu_pilot.yaml`, git `35b20eb`.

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
| full | 3 | 32 | 17.73 | 21.94 | 5.2948 | 6.04 | 18.1 |
| full | 6 | 16 | 17.69 | 21.92 | 5.3823 | 2.97 | 17.8 |
| full | 8 | 12 | 17.72 | 21.92 | 5.4927 | 2.18 | 17.5 |
| full | 10 | 8 | 14.83 | 18.36 | 4.6115 | 1.73 | 17.3 |
| full | 12 | 8 | 17.68 | 21.87 | 5.6433 | 1.42 | 17.0 |
| head_only | 3 | 32 | 16.25 | 20.37 | 4.9138 | 6.51 | 19.5 |
| head_only | 6 | 16 | 16.21 | 20.36 | 4.997 | 3.2 | 19.2 |
| head_only | 8 | 12 | 16.25 | 20.36 | 5.1101 | 2.35 | 18.8 |
| head_only | 10 | 12 | 20.21 | 22.63 | 6.4195 | 1.87 | 18.7 |
| head_only | 12 | 8 | 16.2 | 20.31 | 5.2542 | 1.52 | 18.3 |

All probes (including out-of-memory):

| mode | segment_s | batch | ok | peak_gb | samples_per_s |
|---|---|---|---|---|---|
| full | 3 | 1 | True | 1.16 | 3.95 |
| full | 3 | 2 | True | 1.69 | 5.92 |
| full | 3 | 4 | True | 2.75 | 5.7 |
| full | 3 | 8 | True | 4.9 | 5.86 |
| full | 3 | 16 | True | 9.18 | 5.99 |
| full | 3 | 32 | True | 17.73 | 6.04 |
| full | 3 | 64 | False |  |  |
| full | 3 | 48 | False |  |  |
| full | 6 | 1 | True | 1.74 | 2.96 |
| full | 6 | 2 | True | 2.75 | 2.82 |
| full | 6 | 4 | True | 4.89 | 2.88 |
| full | 6 | 8 | True | 9.17 | 2.95 |
| full | 6 | 16 | True | 17.69 | 2.97 |
| full | 6 | 32 | False |  |  |
| full | 6 | 24 | False |  |  |
| full | 8 | 1 | True | 2.09 | 2.14 |
| full | 8 | 2 | True | 3.46 | 2.09 |
| full | 8 | 4 | True | 6.31 | 2.14 |
| full | 8 | 8 | True | 12.0 | 2.18 |
| full | 8 | 16 | False |  |  |
| full | 8 | 12 | True | 17.72 | 2.18 |
| full | 10 | 1 | True | 2.4 | 1.65 |
| full | 10 | 2 | True | 4.19 | 1.68 |
| full | 10 | 4 | True | 7.73 | 1.71 |
| full | 10 | 8 | True | 14.83 | 1.73 |
| full | 10 | 16 | False |  |  |
| full | 10 | 12 | False |  |  |
| full | 12 | 1 | True | 2.8 | 1.35 |
| full | 12 | 2 | True | 4.89 | 1.38 |
| full | 12 | 4 | True | 9.15 | 1.41 |
| full | 12 | 8 | True | 17.68 | 1.42 |
| full | 12 | 16 | False |  |  |
| full | 12 | 12 | False |  |  |
| head_only | 3 | 1 | True | 0.95 | 4.7 |
| head_only | 3 | 2 | True | 1.4 | 6.76 |
| head_only | 3 | 4 | True | 2.39 | 6.31 |
| head_only | 3 | 8 | True | 4.37 | 6.37 |
| head_only | 3 | 16 | True | 8.33 | 6.47 |
| head_only | 3 | 32 | True | 16.25 | 6.51 |
| head_only | 3 | 64 | False |  |  |
| head_only | 3 | 48 | False |  |  |
| head_only | 6 | 1 | True | 1.44 | 3.31 |
| head_only | 6 | 2 | True | 2.38 | 3.11 |
| head_only | 6 | 4 | True | 4.37 | 3.13 |
| head_only | 6 | 8 | True | 8.32 | 3.18 |
| head_only | 6 | 16 | True | 16.21 | 3.2 |
| head_only | 6 | 32 | False |  |  |
| head_only | 6 | 24 | False |  |  |
| head_only | 8 | 1 | True | 1.77 | 2.37 |
| head_only | 8 | 2 | True | 3.04 | 2.28 |
| head_only | 8 | 4 | True | 5.67 | 2.32 |
| head_only | 8 | 8 | True | 10.94 | 2.34 |
| head_only | 8 | 16 | False |  |  |
| head_only | 8 | 12 | True | 16.25 | 2.35 |
| head_only | 10 | 1 | True | 2.05 | 1.8 |
| head_only | 10 | 2 | True | 3.71 | 1.82 |
| head_only | 10 | 4 | True | 6.99 | 1.85 |
| head_only | 10 | 8 | True | 13.57 | 1.87 |
| head_only | 10 | 16 | False |  |  |
| head_only | 10 | 12 | True | 20.21 | 1.87 |
| head_only | 12 | 1 | True | 2.38 | 1.48 |
| head_only | 12 | 2 | True | 4.36 | 1.49 |
| head_only | 12 | 4 | True | 8.3 | 1.51 |
| head_only | 12 | 8 | True | 16.2 | 1.52 |
| head_only | 12 | 16 | False |  |  |
| head_only | 12 | 12 | False |  |  |

## Simulator throughput

One worker: 1.779 pairs/s of 10.0 s (17.79 audio-s/s). With 8 workers per GPU: ~14.2 pairs/s.

## End-to-end training on simulator output

| segment_s | batch | workers | steps | seconds | samples_per_s | audio_s_per_s | data_wait_frac | peak_gb | loss_first10pct | loss_last10pct |
|---|---|---|---|---|---|---|---|---|---|---|
| 6 | 8 | 8 | 443 | 1201.4 | 2.95 | 17.7 | 0.003 | 9.22 | 4.9022 | 4.4107 |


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
| A | head_only | 6 s x 16 | 3.2 | model | 1 | 6.9 | 1.16 |
| B | full | 6 s x 16 | 2.97 | model | 1 | 37.5 | 6.24 |
| C | full | 6 s x 16 | 2.97 | model | 1 | 74.9 | 12.48 |

**Total: 19.88 GPU-days** (~4.97 days wall-clock on 4 GPUs). Excludes validation, restarts, ablations and the GAN polisher.
