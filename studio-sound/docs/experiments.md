# Experiments

One line per run: date, config, metrics, notes. Newest first.

| Date | Config | Metrics | Notes |
| --- | --- | --- | --- |
| 2026-12-05 | `configs/experiments/gpu_pilot.yaml` | longest_full_segment_s 12, batch 8, peak_gb 17.68, phase2_gpu_days 19.88 | GPU pilot, details in docs/pilot.md (synthetic ingredients) |
| 2026-12-05 | `configs/experiments/gpu_pilot.yaml` | longest_full_segment_s 12, batch 16, peak_gb 34.73, phase2_gpu_days 22.4 | GPU pilot, details in docs/pilot.md (synthetic ingredients) |
| 2026-12-06 | `configs/experiments/repro_16k_dereverb.yaml` | val_fwssnr 11.5311, val_multi_mel_snr 7.0794, val_lsd 4.0916 | 150000 steps; input baseline {'fwssnr': 11.3685, 'multi_mel_snr': -1.9889, 'lsd': 5.6261} |
| 2026-12-06 | `configs/experiments/repro_16k_denoise.yaml` | val_fwssnr 13.8048, val_multi_mel_snr 15.0722, val_lsd 5.8133 | 150000 steps; input baseline {'fwssnr': 6.9835, 'multi_mel_snr': -0.5889, 'lsd': 11.7322} |
| 2026-12-06 | `configs/experiments/repro_16k_both.yaml` | val_fwssnr 8.3572, val_multi_mel_snr 5.9203, val_lsd 6.6421 | 150000 steps; input baseline {'fwssnr': 5.1043, 'multi_mel_snr': -9.1649, 'lsd': 16.3671} |
| 2026-12-11 | `configs/experiments/gpu_pilot.yaml` | longest_full_segment_s 12, batch 8, peak_gb 17.68, phase2_gpu_days 19.67 | GPU pilot, details in docs/pilot.md |
| 2026-12-11 | `configs/experiments/sim_review_partial.yaml` | note checker v2 (calibrate, 300 real-stem pairs): false flags 1.0%, detection pitch 87%, move 87%, delete 45%, add 3%, shift 100% | Replaces the chroma/onset checker (pitch 7%, move 5%, delete 5%). Found by an autoresearch loop on a separate 400-pair benchmark (dev score 0.02 -> 0.86; held-out songs 0.78: pitch 94-100%, move 86-95%, delete 76-100%, add 5-30%, shift 100%). Works on drums. Weak: quiet added notes, quiet deletions. Calibrated on partial RawStems without WHAM!. |
