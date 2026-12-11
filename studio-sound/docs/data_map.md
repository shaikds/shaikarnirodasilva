# Data map (2026-12-11)

Every dataset the project uses or may use: size, how to get it, whether it is here, what is in it, where it is used.

- **Size** = download size from the registry or the dataset page. "On disk" = what `~/studio_data` holds now (unpacked, so usually larger).
- **Auto** = `python -m studio_sound.data.download <name>` fetches it. **Manual** = a human has to sign up, fill in a form, click a download, or generate it.
- **Phase 2 needs it?** Required = training or evaluation cannot run without it. Optional = helps, skip if time or disk is short.

## Clean sources (the "studio" target the model learns to reproduce)

| Dataset | Size | Auto / manual | Here? | What is in it | Where it is used | Phase 2 needs it? |
| --- | --- | --- | --- | --- | --- | --- |
| RawStems | 187.5 GB (6 zips of ~31 GB) | Auto (Hugging Face). Over 50 GB: needs `--allow-large` and the owner's OK | **Partial**, 161 GB on disk: zips 1-4 unpacked, zip 5 partial, zip 6 missing. **Download on hold**: starts only after the owner approves again | 578 songs, 354 h of multitrack stems: drums (one file per mic), bass, guitars, keys, synths, orchestra, vocals. Rights stay with the artists | **Main training targets** (phase 2). Vocal stems dropped; distorted guitar and drum mics are being re-decided (questions.md row 22) | **Required** |
| GuitarSet | 1 GB | Auto (Zenodo) | Yes, 0.9 GB | ~3 h of solo acoustic guitar, 6 players | Extra clean acoustic-guitar targets; used for the long listening examples | Optional, cheap, recommended |
| Medley-solos-DB | 2 GB (11 GB unpacked) | Auto (Zenodo) | Yes, 11 GB | 21,572 clips of 2.97 s, 8 instruments (includes distorted electric guitar, no drums or bass) | Phase 1 reproduction run only (16 kHz) | Not needed |
| MoisesDB | 83 GB (unverified; other sources say 149 GB) | **Manual**: request access through music.ai/research | No | Song stems, some with effects | Extra targets | Optional, **skip** (big, access form, effects in stems) |
| URMP | 12.5 GB | **Manual**: browser download from the Dryad page (no script) | No | 44 pieces, strings and winds recorded separately | Extra targets for strings/winds | Optional |
| Spheres | 25.3 GB for the part we want (Multichannel 25.25 + RIRs 0.02) | **Auto** (Zenodo 17347681, CC BY-SA 4.0). The registry said manual and 6 GB: wrong, fixed today | No | Orchestra close mics, solos, room measurements. Not fetched: ClapsAndSweeps 18.56 GB, StereoMix 2.8 GB | Extra targets (orchestral) | Optional, low priority for the instrument scope |

## Noise (background sounds mixed into the clean clip)

| Dataset | Size | Auto / manual | Here? | What is in it | Where it is used | Phase 2 needs it? |
| --- | --- | --- | --- | --- | --- | --- |
| DEMAND | 6 GB | Auto (Zenodo) | Yes, 9.7 GB | 16 environments (street, cafe, kitchen, bus...), no music | Phase 1 reproduction (the DSME protocol) and phase 2 training | **Required** (small, clean of music, but few environments) |
| FSD50K | 31 GB | Auto (Zenodo) | Yes, 32 GB | ~51,000 Freesound clips, 200 classes. Music, instrument and singing classes removed by `labels.py` | Phase 2 training | **Required** |
| DNS5 noise (fullband) | 39 GB | Auto (Azure URL, 9 archives). Was 0.35 MB/s, now parallel at ~15 MB/s | **Downloading** (job 25428795, ~1 GB per minute), then manifest and archive cleanup run automatically | AudioSet and Freesound noise clips. AudioSet-derived files can contain music: filtered by file name and checked with the AST tagger | Phase 2 training. Replaces WHAM! | **Required** |
| WHAM! noise | 17.6 GB | Auto (URL) | Yes, 28 GB | Urban ambience (cafes, bars, parks), speech removed. **43% of files contain music** (AST tagger, score >= 0.3) | **Removed from training** (owner approved). Test split kept for the "unseen noise" evaluation. Deleting the train/val files (25 GB) is up to the owner: `python3 ~/studio_jobs/delete_wham_train_val.py --yes` | Not for training |

## Room and microphone responses (how a room and a phone mic colour the sound)

| Dataset | Size | Auto / manual | Here? | What is in it | Where it is used | Phase 2 needs it? |
| --- | --- | --- | --- | --- | --- | --- |
| MIT IR Survey | 0.1 GB | Auto (URL) | Yes | 271 real room impulse responses | Phase 2 room stage | **Required** |
| DNS5 RIRs | 5.9 GB | Auto (URL) | Yes, 2.1 GB | Simulated and real room responses; the DSME protocol's source | Phase 1 reproduction and phase 2 room stage | **Required** |
| Simulated shoebox rooms | 0.7 GB on disk | **Generated** by `scripts/make_pra_rirs.py` (pyroomacoustics), not downloaded | Yes | Image-source rooms, RT60 0.2-1.2 s, 0.3-5 m | Phase 2 room stage | Required (already built) |
| MicIRP | 0.05 GB | **Manual**: downloaded by hand from the project site (done) | Yes, 6 MB | 66 microphone/device responses | Phase 2 microphone stage | **Required** |

## Model weights and tools

| Item | Size | Auto / manual | Here? | What it is | Where it is used | Phase 2 needs it? |
| --- | --- | --- | --- | --- | --- | --- |
| BS-RoFormer-SW | 0.7 GB | Auto (Hugging Face) | Yes | Pretrained 6-stem separator | Starting weights of the phase 2 cleaner | **Required** |
| A2SB | 6.4 GB | Auto (Hugging Face) | Yes | NVIDIA audio restoration diffusion model | Polisher v2, later | Not yet |
| MERT-v1-95M | 1.5 GB | Auto (Hugging Face) | Yes | Music feature model (24 kHz) | Optional feature-loss experiment | Optional |
| Audiobox Aesthetics, fadtk | small | pip install (the "manual" in the registry just means "not a dataset download") | Yes, in the `studio-eval` conda env | Quality score without a reference; FAD | Evaluation of real recordings | **Required** for the real-recording evaluation |

## Real recordings for testing only (never used for training)

| Dataset | Size | Auto / manual | Here? | What is in it | Phase 2 needs it? |
| --- | --- | --- | --- | --- | --- |
| RawStems `msr_test_set` | 30 GB | Auto (same Hugging Face repo; fetched separately) | Yes, 30 GB | **18,000 paired clips: 9 categories x 1,000 (mixture = damaged input, target = clean)**: Bass, Gtr, Gtr_AG (acoustic), Gtr_EG (electric), Kbs, Orch, Rhy (drums), Synth, Voc. Whether the damage is real or simulated is not verified | Paired test set that matches our scope (drums, guitars, bass). Not used yet | **Recommended** as the first test set |
| Solos | not downloaded | Manual (YouTube IDs on GitHub + yt-dlp) | No | 754 recordings, orchestral instruments only (no guitar, drums or bass) | Dropped by the owner (2026-12-11): not needed | No |
| MSR Challenge blind set (msrchallenge.com) | not found | **Manual**: sign-up | No | 500 clips, 48 kHz, no ground truth. **Not the same as MRSAudio** (Hugging Face `MRSAudio/MRSAudio`): that is a different dataset, 500 h of spatial (binaural / ambisonic) recordings of speech, singing, daily sounds and 23 instruments (MRSMusic, 69 h), CC BY-SA 4.0, built for spatial audio research. Not needed here: its recordings already contain the room and are stereo | Optional |
| CCF-AATC 2026 Track 1 | not found | **Manual**: registration on ccf-aatc.org.cn | No | Music after amplified playback, 16 kHz, timing offsets | Optional |
| Our own phone recordings (`~/real_test/`) | tiny | Made by the owner | Yes (6 clips) | Real phone-like clips of guitar, bass, drums | **Required**: the model must be judged on these |

## Phase 2 readiness (what is mandatory and where it stands)

| Mandatory item | Status |
| --- | --- |
| DEMAND, FSD50K | On disk |
| DNS5 noise | Downloading (33 of 39 GB), then manifest and archive cleanup run automatically |
| MIT IR, DNS5 RIR, simulated rooms, MicIRP | On disk |
| BS-RoFormer-SW weights | On disk |
| Audiobox Aesthetics, fadtk | Installed in the `studio-eval` conda env |
| Real recordings for testing | 6 clips of the owner's, plus `msr_test_set` (18,000 paired clips) on disk |
| **RawStems** | **Partial (161 GB). Waiting for the owner's approval before the rest is downloaded** |

## What is left to fetch

1. **DNS5 noise**: running, minutes left.
2. **RawStems remainder** (~30 GB plus unpacking, needs `--allow-large`): **on hold until the owner approves again.**
3. **Optional** (not needed for phase 2): Spheres (25 GB, automatic), URMP (12.5 GB, by hand). Skip: MoisesDB, Solos.

Disk: `~/studio_data` holds about 330 GB now. After DNS5's archives are deleted it drops by ~31 GB. The home quota is enforced and its size is unknown: delete only with the owner's approval.
