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

## Phase 1 final report (2026-12-11)

Phase 1 is done except for the owner's decisions below. I stopped at the gate and did not start phase 2.

### Gate status

| Gate item | Status | Evidence |
| --- | --- | --- |
| Simulated clips sound like real phone recordings | **Met, with 5 of 50 pairs to fix** | Owner listened to 50 pairs (10 s, 44.1 kHz): they sound like phone recordings. In 5 pairs (27, 33, 36, 37, 40) the degraded clip has an extra or different instrument than the target. Causes: WHAM! noise that contains music (43% of its files, AST tagger) and drum-overhead stems that hold the whole kit. Phase 1 models are not affected (trained on Medley + DEMAND). Fix proposed, not applied (see decisions). |
| Reproduction in range | **Met (slightly below the paper)** | Medley-solos-DB, 16 kHz, 150k steps, small band-split RoFormer from scratch. Validation fwSSNR: denoise **13.80** (MP-SENet 14.22, DSME 14.80), dereverb **11.53** (DSME 12.15), both 8.36 (no paper number). Test set (2,000 clips): denoise 10.31 -> 18.46, dereverb 11.82 -> 11.92, both 8.14 -> 9.80. Dereverb fwSSNR barely moves, but the other metrics improve strongly (multi-mel SNR 0.3 -> 7.9, LSD 5.5 -> 4.2). Val and test inputs differ because DEMAND val and test are one environment each, so numbers are not directly comparable with the paper. Unseen noise (WHAM!, 500 clips): denoise 5.01 -> 11.64, both 4.44 -> 7.14. |
| Evaluation harness and note-change checker work | **Met for the harness; checker works but is weak on deletions and additions** | `eval --pred --ref` runs all metrics; (clean, clean) gives perfect scores and no flags; (degraded, clean) is clearly worse. The first checker (chroma + onset) failed on real stems (pitch 7%, move 5%, delete 5%; its onset threshold could never fire; no drum support). Replaced today by a phase-coherent checker found with an autoresearch loop. Calibrated on 300 real-stem pairs: 1% false flags; pitch 87%, move 87%, shift 100%, **delete 45%, add 3%**. Works on drums. |
| Licenses logged, RawStems weights question flagged | **Logged; question open for the owner** | `docs/LICENSES.md`. RawStems audio is Mixing Secrets multitracks: rights stay with the artists, free for academic/research use only. **Whether weights trained on RawStems may be published is not decided here: owner to decide.** BS-RoFormer-SW weights are CC BY-NC-SA 4.0 (non-commercial, share-alike), A2SB is NVIDIA non-commercial. |
| GPU pilot numbers | **Met** | RTX 4090, real ingredients, `docs/pilot.md`: 17.7 GB peak at 6 s x batch 16 (2.99 samples/s), a 12 s segment fits at batch 8 (17.7 GB, 1.43 samples/s); data loading is not a bottleneck (0.5% wait). Phase 2 estimate **19.67 GPU-days** (phase A 1.15, B 6.2, C 12.4), assuming 4 GPUs; with the cluster's 2-GPU cap about 10 days of wall time, i.e. two runs under the 7-day limit. RTX 6000 Ada: 22.4 GPU-days (slower per GPU). |

### Real recordings (owner's YouTube clips, 10 s each)

Bass, drums and electric guitar from real songs, run through the three phase 1 models. Owner's listening verdict: **small improvement on guitars, drums only destroyed.** Measured: mostly level reduction (1-14 dB) with little SNR gain; drums lose low end and cymbals. Expected: Medley-solos-DB has no drums, bass or electric guitar. Phase 1 models are a proof of concept, not a product.

### Problems found and fixed during phase 1

- Home-folder disk quota crashed two trainings at step ~40,100 (resumed from checkpoints, all three finished).
- A bug in `hash_splits` left val/test empty for tiny groups (fixed).
- WHAM! contains music; RawStems overhead stems hold whole drum kits; the registry had Spheres wrong (it is open on Zenodo, 25.3 GB for the part we use).
- DNS5 downloads were limited to 0.35 MB/s per connection; the downloader now uses 16 parallel connections (about 40x faster).
- The note checker failed on real data and was replaced.

### Decisions for the owner

1. **Scope (answered 2026-12-11):** instruments only, no vocals. Apply it to the data filters for phase 2: restore distorted guitar (RawStems and Medley filters), sum each song's drum mics into one kit stem (resolves question 19), keep overhead stems, keep vocal exclusions, drop WHAM! from the training noise (DNS5 noise replaces it; keep WHAM! for the unseen-noise evaluation). CLAUDE.md and the PRD still say "no distorted electric guitar" and need updating.
2. **Note checker:** is 87% / 87% / 100% (pitch / move / shift) with 45% deletions and 3% additions enough for the phase 2 gate? Proposed: yes for phase 1; recalibrate on real model outputs in phase 2 and rely on listening tests for quiet deletions and additions.
3. **RawStems weights:** may weights trained on RawStems be published?
4. **RawStems download:** about 30 GB remain (needs `--allow-large`).
5. **Phase 2 start.**
