# GPU pilot (phase 1 task 6)

Run 2026-12-05 19:54 on `NVIDIA RTX 6000 Ada Generation` (torch 2.15.0+cu132, lightning 2.6.6), config `configs/experiments/gpu_pilot.yaml`, git `ded1fd4`.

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
| full | 3 | 64 | 34.81 | 42.0 | 12.0328 | 5.32 | 16.0 |
| full | 6 | 32 | 34.75 | 41.93 | 12.1864 | 2.63 | 15.8 |
| full | 8 | 24 | 34.82 | 41.97 | 12.4248 | 1.93 | 15.5 |
| full | 10 | 16 | 29.05 | 35.96 | 10.4166 | 1.54 | 15.4 |
| full | 12 | 16 | 34.73 | 41.88 | 12.7964 | 1.25 | 15.0 |
| head_only | 3 | 64 | 32.07 | 40.24 | 11.1765 | 5.73 | 17.2 |
| head_only | 6 | 32 | 32.01 | 36.76 | 11.3119 | 2.83 | 17.0 |
| head_only | 8 | 24 | 32.08 | 39.07 | 11.6166 | 2.07 | 16.5 |
| head_only | 10 | 16 | 26.73 | 32.62 | 9.6492 | 1.66 | 16.6 |
| head_only | 12 | 16 | 31.99 | 38.99 | 11.899 | 1.34 | 16.1 |

All probes (including out-of-memory):

| mode | segment_s | batch | ok | peak_gb | samples_per_s |
|---|---|---|---|---|---|
| full | 3 | 1 | True | 1.17 | 4.69 |
| full | 3 | 2 | True | 1.69 | 6.0 |
| full | 3 | 4 | True | 2.75 | 5.58 |
| full | 3 | 8 | True | 4.9 | 5.29 |
| full | 3 | 16 | True | 9.18 | 5.32 |
| full | 3 | 32 | True | 17.73 | 5.33 |
| full | 3 | 64 | True | 34.81 | 5.32 |
| full | 6 | 1 | True | 1.69 | 2.99 |
| full | 6 | 2 | True | 2.75 | 2.73 |
| full | 6 | 4 | True | 4.89 | 2.6 |
| full | 6 | 8 | True | 9.17 | 2.63 |
| full | 6 | 16 | True | 17.69 | 2.63 |
| full | 6 | 32 | True | 34.75 | 2.63 |
| full | 6 | 64 | False |  |  |
| full | 6 | 48 | False |  |  |
| full | 8 | 1 | True | 2.14 | 2.16 |
| full | 8 | 2 | True | 3.46 | 1.96 |
| full | 8 | 4 | True | 6.31 | 1.94 |
| full | 8 | 8 | True | 12.0 | 1.94 |
| full | 8 | 16 | True | 23.38 | 1.94 |
| full | 8 | 32 | False |  |  |
| full | 8 | 24 | True | 34.82 | 1.93 |
| full | 10 | 1 | True | 2.4 | 1.66 |
| full | 10 | 2 | True | 4.19 | 1.54 |
| full | 10 | 4 | True | 7.73 | 1.54 |
| full | 10 | 8 | True | 14.83 | 1.54 |
| full | 10 | 16 | True | 29.05 | 1.54 |
| full | 10 | 32 | False |  |  |
| full | 10 | 24 | False |  |  |
| full | 12 | 1 | True | 2.84 | 1.3 |
| full | 12 | 2 | True | 4.89 | 1.25 |
| full | 12 | 4 | True | 9.15 | 1.26 |
| full | 12 | 8 | True | 17.68 | 1.26 |
| full | 12 | 16 | True | 34.73 | 1.25 |
| full | 12 | 32 | False |  |  |
| full | 12 | 24 | False |  |  |
| head_only | 3 | 1 | True | 1.0 | 6.09 |
| head_only | 3 | 2 | True | 1.4 | 6.95 |
| head_only | 3 | 4 | True | 2.39 | 6.1 |
| head_only | 3 | 8 | True | 4.37 | 5.7 |
| head_only | 3 | 16 | True | 8.33 | 5.72 |
| head_only | 3 | 32 | True | 16.25 | 5.73 |
| head_only | 3 | 64 | True | 32.07 | 5.73 |
| head_only | 6 | 1 | True | 1.4 | 3.36 |
| head_only | 6 | 2 | True | 2.38 | 3.01 |
| head_only | 6 | 4 | True | 4.37 | 2.82 |
| head_only | 6 | 8 | True | 8.32 | 2.83 |
| head_only | 6 | 16 | True | 16.21 | 2.83 |
| head_only | 6 | 32 | True | 32.01 | 2.83 |
| head_only | 6 | 64 | False |  |  |
| head_only | 6 | 48 | False |  |  |
| head_only | 8 | 1 | True | 1.82 | 2.41 |
| head_only | 8 | 2 | True | 3.04 | 2.13 |
| head_only | 8 | 4 | True | 5.67 | 2.09 |
| head_only | 8 | 8 | True | 10.94 | 2.09 |
| head_only | 8 | 16 | True | 21.47 | 2.08 |
| head_only | 8 | 32 | False |  |  |
| head_only | 8 | 24 | True | 32.08 | 2.07 |
| head_only | 10 | 1 | True | 2.05 | 1.86 |
| head_only | 10 | 2 | True | 3.71 | 1.67 |
| head_only | 10 | 4 | True | 6.99 | 1.66 |
| head_only | 10 | 8 | True | 13.57 | 1.66 |
| head_only | 10 | 16 | True | 26.73 | 1.66 |
| head_only | 10 | 32 | False |  |  |
| head_only | 10 | 24 | False |  |  |
| head_only | 12 | 1 | True | 2.46 | 1.43 |
| head_only | 12 | 2 | True | 4.36 | 1.36 |
| head_only | 12 | 4 | True | 8.3 | 1.36 |
| head_only | 12 | 8 | True | 16.2 | 1.36 |
| head_only | 12 | 16 | True | 31.99 | 1.34 |
| head_only | 12 | 32 | False |  |  |
| head_only | 12 | 24 | False |  |  |

## Simulator throughput

One worker: 3.399 pairs/s of 10.0 s (33.99 audio-s/s). With 8 workers per GPU: ~27.2 pairs/s.

## End-to-end training on simulator output

| segment_s | batch | workers | steps | seconds | samples_per_s | audio_s_per_s | data_wait_frac | peak_gb | loss_first10pct | loss_last10pct |
|---|---|---|---|---|---|---|---|---|---|---|
| 6 | 8 | 8 | 394 | 1202.3 | 2.62 | 15.7 | 0.002 | 9.27 | 4.866 | 4.4683 |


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
| A | head_only | 6 s x 32 | 2.83 | model | 1 | 7.8 | 1.31 |
| B | full | 6 s x 32 | 2.63 | model | 1 | 42.2 | 7.03 |
| C | full | 6 s x 32 | 2.63 | model | 1 | 84.4 | 14.06 |

**Total: 22.4 GPU-days** (~5.6 days wall-clock on 4 GPUs). Excludes validation, restarts, ablations and the GAN polisher.
