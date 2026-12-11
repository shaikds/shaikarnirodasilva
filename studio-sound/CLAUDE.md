# Studio Sound: build brief

Open-source model and app that turns a noisy phone recording of **one instrument** into a clean, studio-like recording, without changing the performance.

**Your current job: phase 1 only** (see "Phase 1 tasks"). Stop at the phase 1 gate and report back. Don't start phase 2 unless asked.

Background docs (exported from claude.ai into `docs/`):
- `docs/PRD.md`: product goals, requirements (F1–F16, Q1–Q10), metrics, release plan
- `docs/research.md`: state of the art, data, simulator, training, evaluation
- `docs/pretrained.md`: what to fine-tune vs. build, and how

This file is the source of truth if they disagree.

---

## Fixed decisions

| Topic | Decision |
| --- | --- |
| Task | Universal solo-instrument restoration. **Instruments only, no vocals for now** (owner decision 2026-12-11; docs/questions.md row 22). In scope: drums, acoustic and electric guitar (distorted included), bass, other instruments |
| Fixes | Background noise, room reverb, mic coloration, AGC pumping, clipping, codec artifacts, lost high frequencies |
| Out of scope | Mixing/mastering, separating other music (backing tracks), real-time, on-device, stereo |
| Fidelity | Hard rule: never change notes, timing, dynamics or the player's timbre. Generate only what was lost |
| Sample rate | Model runs at **44.1 kHz mono** (matches pretrained checkpoints). App resamples to 48 kHz on output |
| Runtime | Offline, GPU server, non-causal (whole clip). Long clips: overlap-add chunks |
| License | Research / non-commercial release. Borrowed weights: BS-RoFormer-SW (CC-BY-NC-SA-4.0), A2SB (NVIDIA non-commercial). RawStems audio rights stay with creators |
| Compute | University RTX 4090 cluster (24 GB). bf16, gradient checkpointing, DDP |
| Training framework | **PyTorch Lightning** for everything that trains or runs the model (training, validation, checkpoints, DDP, bf16, inference, GPU pilot). The network stays a plain `nn.Module` (owner's decision, 2026-12-04) |

## Where things run

| Environment | Use it for | Limits |
| --- | --- | --- |
| Claude Code cloud session (claude.ai/code or the phone app) | Writing code, tests, small-sample runs | No GPU; about 4 vCPUs, 16 GB RAM, 30 GB disk; idle sessions pause; long commands are cut off after about 30 min |
| University RTX 4090 cluster (or a rented single-GPU server) | Full dataset downloads, training, the GPU pilot | Shared; ask before long jobs |

Rules that follow from this:

- The repo lives on GitHub. **Commit and push at the end of every task**, so the cluster can pull it.
- Every script runs unchanged in both places: command-line arguments, no hard-coded paths, data root from the `STUDIO_DATA` environment variable, device auto-detected (CUDA, else CPU).
- **No dataset downloads in cloud sessions, not even samples** (owner's decision, 2026-12-02). All dataset and checkpoint downloads run on the cluster. In the cloud, test download and manifest code against small local fake files only. The download CLI refuses real downloads when it detects a cloud session.
- In cloud sessions, training means a **smoke test only** (a few steps on CPU, proving the code runs). Real training happens on the cluster.
- If a download is blocked in the cloud session, the site isn't in the environment's allowed domains: write it in `docs/questions.md` and continue with what you have.

## Before you start (human checklist)

- [ ] GitHub repo created, with this `CLAUDE.md` at the root and the exported docs in `docs/`
- [ ] Cloud environment set to **Limited** network access, with dataset hosts added to **Allowed domains** (at least `huggingface.co`, `*.huggingface.co`, `zenodo.org`, plus each dataset's own host)
- [ ] Cluster account working, with a storage path for datasets (hundreds of GB) set as `STUDIO_DATA`
- [ ] Decide who runs cluster jobs: you by hand, or Claude Code installed on the cluster and driven with Remote Control

## Architecture (for context; phase 1 builds only the pieces marked ★)

Two steps on the complex STFT:

1. **Cleaner (predictive).** Band-split RoFormer.
   - Init from **BS-RoFormer-SW** (6-stem separator; current host on Hugging Face: `enerjazzer/BS-ROFO-SW-Fixed`; reference implementation `lucidrains/BS-RoFormer`, training reference `ZFTurbo/Music-Source-Separation-Training`). Keep a local copy of the checkpoint; the original host was deleted once.
   - Keep band-split + transformer layers. **Drop the mask heads.** New head predicts the clean complex spectrum directly; zero-init its last layer so the model starts as identity (output = input).
   - Feed per-band log-RMS energy alongside the normalized band, so absolute band levels survive.
   - Loss: L1 waveform + multi-resolution STFT. Optional ablation: frozen MERT feature loss (MERT runs at 24 kHz, so it can't judge > 12 kHz).
   - Fine-tune in phases: A) new head only, B) + transformer layers at ~10× lower LR, C) everything at low LR.
2. **Polisher (generative, residual).** Takes noisy input + frozen cleaner output, predicts a correction added to the cleaner output.
   - v1: GAN (multi-resolution STFT + CQT discriminators with spectral norm, feature matching, chroma loss). Phase 2.
   - v2: fine-tune A2SB (`github.com/NVIDIA/diffusion-audio-restoration`). Later.

★ Phase 1 builds: project skeleton, data prep, **damage simulator**, **evaluation suite incl. note-change checker**, a **small from-scratch cleaner at 16 kHz** for the reproduction run, and a GPU throughput pilot.

## Damage simulator spec (★ phase 1)

Applied on the fly, in physical recording order, all ranges configurable, fully seeded:

1. **Source:** clean dry stem, 10 s excerpts with activity (skip silence), random gain/loudness.
2. **Room:** convolve with an RIR. Real (e.g. MIT IR survey) + simulated (DNS5 set, pyroomacoustics). Distance from close to far.
3. **Noise:** DNS5 noise, DEMAND, FSD50K, across a wide SNR range (WHAM! is evaluation-only: 43% of its files contain music). **Exclude every music/instrument/singing class**, or the model learns to delete instruments.
4. **Microphone:** convolve with device IRs (MicIRP, 66 devices) + random low/high shelves and band limits.
5. **Phone DSP:** AGC/compressor, clipping, phone noise-suppression artifacts, resampling, AAC/Opus at several bitrates (via ffmpeg).

**Target for dereverberation:** the dry stem shifted by the direct-path delay (estimate from the RIR's direct peak), not an early-reflection target.

Each stage must be switchable on/off (needed for the "simulator with vs. without mic + phone stages" ablation).

## Data

| Dataset | Use | Notes |
| --- | --- | --- |
| RawStems (HF: `yongyizang/RawStems`) | Main clean targets, 578 songs / 354 h | Drop vocals, room mics, effects, distorted drum buses (distorted guitar and bass are kept). A song's drum mics are summed into one kit. Filter noisy/bleeding stems with a quality scorer |
| MoisesDB, GuitarSet, URMP, Spheres | Extra clean targets | MoisesDB stems may contain effects: filter |
| Medley-solos-DB (Zenodo 3464194) | 16 kHz reproduction run | Remove distorted electric guitar (phase 1 reproduction protocol only) |
| Noise / RIR / mic IR sets above | Simulator ingredients | Record each license |
| CCF-AATC 2026 Track 1, Solos, MSR Challenge blind set | Real-world **testing only**, never training | CCF-AATC is 16 kHz with timing offsets: align first |

Never commit audio to git. Keep `data/manifests/*.csv` (path, duration, split, license) instead.

## Evaluation (★ phase 1 builds the harness)

- Synthetic tier (clean reference): Multi-Mel-SNR, Zimtohrli, ViSQOL, log-spectral distance, FAD (`microsoft/fadtk`). Also fwSSNR, MRS, L1-SD for the 16 kHz reproduction.
- Real tier, no reference: Audiobox Aesthetics Production Quality (`facebookresearch/audiobox-aesthetics`), per-clip FAD against a clean reference set.
- **Note-change checker:** compare chroma and onset times between input and output per clip; report a drift score and flag clips over a threshold. Calibrate the threshold on clean vs. lightly degraded pairs.
- Don't use SI-SDR as a headline metric (it punishes good restorations for tiny phase/timing shifts). Report it only as secondary.

## Phase 1 tasks

Work in this order. Each task has a "done when" check; report results for each.

1. **Project skeleton**
   - Python 3.11, PyTorch, config files (one YAML per experiment), seeded everything, `pytest`.
   - Layout: `studio_sound/{data,sim,models,train,eval}`, `configs/`, `scripts/`, `tests/`, `docs/`.
   - Done when: `pytest` passes and one command prints the resolved config.
2. **Data prep + license log**
   - Download scripts and manifests for Medley-solos-DB, RawStems, the noise/RIR/mic-IR sets.
   - Write `docs/LICENSES.md`: one row per dataset and checkpoint with license and link.
   - Done when: manifests exist with durations and splits; `docs/LICENSES.md` is complete.
   - **Where:** write the download scripts in the cloud session and test them on local fake files. All downloads (samples and full) run on the cluster.
   - **Ask before any single download over 50 GB.**
3. **Damage simulator**
   - Implement stages 1–5 above as composable, switchable modules with config ranges.
   - Tests: output length, no NaNs, no clipping before the clipping stage, target/input alignment after the direct-path shift.
   - Export 50 random (degraded, target) pairs at 44.1 kHz into `outputs/sim_review/` with a CSV of the parameters used.
   - Done when: tests pass and the 50 pairs are ready for a human listening check.
4. **Evaluation harness**
   - All metrics above behind one command: `eval --pred DIR --ref DIR` (reference optional).
   - Note-change checker with a calibrated threshold.
   - Done when: running it on (clean, clean) gives perfect scores and zero flags, and on (degraded, clean) gives clearly worse scores.
5. **Reproduction run (16 kHz)**
   - Follow the DSME protocol on Medley-solos-DB: DEMAND noise at 0–5 dB SNR, DNS-challenge RIRs; tasks: denoising, dereverberation, both.
   - Train a small band-split cleaner with a direct-mapping head **from scratch**.
   - Published reference (DSME, arXiv 2609.03357): denoising fwSSNR 14.80 (DSME) and 14.22 (MP-SENet); dereverberation fwSSNR 12.15 (DSME).
   - Done when: our denoising fwSSNR is close to the MP-SENet number or better. If far below, find out why before moving on.
   - **Where:** build it and run a CPU smoke test in the cloud session; the real training run happens on one cluster GPU. Write `scripts/run_repro.sh` with the exact command, so a human (or Claude Code on the cluster) can launch it.
6. **GPU pilot (one hour, one RTX 4090)**
   - Load BS-RoFormer-SW, swap in the new head, train on simulator output at 44.1 kHz with bf16 + gradient checkpointing.
   - Report: peak memory, samples/second, the largest segment length and batch size that fit, and estimated GPU-days for phase 2.
   - Done when: the numbers are in `docs/pilot.md`.
   - **Where:** write `scripts/gpu_pilot.sh` in the cloud session; it runs on the cluster or a rented RTX 4090.

## Phase 1 gate (stop here)

- Simulated clips sound like real phone recordings (human checks the 50 pairs).
- Reproduction result is in range.
- Evaluation harness and note-change checker work.
- Licenses logged, including whether model weights trained on RawStems may be published (**flag this to the human; don't decide it**).
- GPU pilot numbers are written down.

## Working rules

- Fidelity beats polish: never add a component that can rewrite notes without the note-change checker covering it.
- Every experiment = one config file + a results line in `docs/experiments.md` (date, config, metrics, notes).
- Prefer small, tested modules over large scripts.
- Don't start long cluster jobs without asking. Short single-GPU runs are fine.
- Commit and push after every task.
- When something in the docs is ambiguous, write the question in `docs/questions.md` and continue with the safest reading.
