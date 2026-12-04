# Cluster runbook: from logging in to finished training

Written for a SLURM cluster (`sbatch`, `squeue`). Each step lists how long it takes.
Replace anything in `<angle brackets>`. If a command fails, send Claude the last 30 lines of its output.

If Claude Code runs on the cluster itself (BGU), give it `docs/CLUSTER_CLAUDE.md`: the same steps with
BGU details, the order of work and what the owner has approved.

| Part | What | Your time | Waiting |
| --- | --- | --- | --- |
| 1 | Connect | 2 min | |
| 2 | One-time setup | 30–60 min | |
| 3 | Download data, build manifests | 10 min | 1–4 h |
| 4 | Start the three training runs | 10 min | |
| 5 | While training runs | 5 min | 3–12 h each (24 h booked) |
| 6 | When it ends: read the result, save it | 15 min | |
| 7 | The other phase 1 jobs | 10 min each | |

---

## Part 1. Connect (every time)

1. If you're off campus, connect to the university VPN.
2. Log in:
   ```bash
   ssh <username>@<cluster-login-address>
   ```
3. Start or reattach a `tmux` session, so long commands survive a dropped connection:
   ```bash
   tmux new -s studio        # first time
   tmux attach -t studio     # later
   ```
   Detach with `Ctrl-b`, then `d`. The session keeps running.

## Part 2. One-time setup

4. **Give the cluster access to GitHub** (the repo may be private):
   ```bash
   ssh-keygen -t ed25519 -C cluster     # press Enter three times
   cat ~/.ssh/id_ed25519.pub            # copy the whole line
   ```
   On github.com: Settings → SSH and GPG keys → New SSH key → paste → Save. Then:
   ```bash
   ssh -T git@github.com                # answer "yes"; should greet you by name
   git config --global user.name "<your name>"
   git config --global user.email "<your GitHub email>"
   ```
   If `ssh -T` hangs (port 22 blocked), use HTTPS with a personal access token instead.

5. **Get the code** into your project space (a place with a few GB free):
   ```bash
   cd <your project folder>
   git clone -b claude/studio-sound-brief-bvy6oc git@github.com:shaikds/shaikarnirodasilva.git
   cd shaikarnirodasilva/studio-sound
   ```
   Every later command runs from this `studio-sound` folder.

6. **Python environment** (Python 3.11, ffmpeg and zip included):
   ```bash
   # Only if `conda` doesn't exist yet: install Miniforge (5 min)
   curl -L -O https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
   bash Miniforge3-Linux-x86_64.sh -b -p $HOME/miniforge3
   source $HOME/miniforge3/etc/profile.d/conda.sh

   conda create -n studio -c conda-forge python=3.11 ffmpeg zip -y
   conda activate studio
   pip install -e ".[dev,download]"
   ```
   If your home folder has a small quota (under ~15 GB), install Miniforge on project storage
   instead (`-p <big storage>/miniforge3`) and use that path in step 7.

7. **Cluster settings file** (edited once, never committed):
   ```bash
   cp scripts/slurm/env.example.sh scripts/slurm/env.sh
   nano scripts/slurm/env.sh
   ```
   Set `STUDIO_DATA` to a folder on big storage (about 200 GB free), fix the Miniforge path if
   you changed it, and add `module load` lines only if your cluster needs them. Then:
   ```bash
   source scripts/slurm/env.sh && mkdir -p "$STUDIO_DATA" && df -h "$STUDIO_DATA"
   ```

8. **Check the GPU works with PyTorch** (short interactive job):
   ```bash
   srun --gres=gpu:1 --time=00:10:00 --pty bash -c \
     'nvidia-smi; source scripts/slurm/env.sh; python -c "import torch; print(torch.__version__, torch.cuda.is_available())"'
   ```
   It must print `True`. If it prints `False`, the cluster's driver is older than this PyTorch
   build. Note the "CUDA Version" at the top right of `nvidia-smi`, then install the matching
   build from pytorch.org/get-started/locally, for example for CUDA 12.6:
   ```bash
   pip install --force-reinstall torch torchaudio --index-url https://download.pytorch.org/whl/cu126
   ```
   and run the check again. If your cluster needs a partition or account, add `-p <partition>`
   / `-A <account>` to every `srun` and `sbatch` (`sinfo` lists partitions).

9. **Run the tests** (2 min, CPU):
   ```bash
   srun --cpus-per-task=4 --mem=16G --time=00:30:00 --pty bash -c 'source scripts/slurm/env.sh; pytest'
   ```
   Expect `92 passed` (or more).

## Part 3. Download data and build manifests (1–4 h, no GPU)

10. In tmux, on the login node (compute nodes often have no internet):
    ```bash
    source scripts/slurm/env.sh
    bash scripts/cluster_task2.sh 2>&1 | tee task2.log
    ```
    Detach (`Ctrl-b d`) and come back later. It downloads about 63 GB (Medley-solos-DB, DEMAND,
    MIT IRs, DNS5 room IRs, FSD50K, WHAM! noise, the BS-RoFormer-SW checkpoint), unpacks it and
    builds the manifests. It is safe to re-run: finished files are skipped, partial ones resume.

11. **Check it worked:**
    ```bash
    grep -E "FAILED|REFUSED" task2.log     # should print nothing
    ls data/manifests/                     # medley_solos.csv demand.csv dns5_rir.csv ... present
    ```
    If anything failed, send Claude `task2.log`. The WHAM! link was written from memory and is the
    most likely to fail; the 16 kHz training doesn't need WHAM!.

12. **Save the manifests to GitHub** (CSV lists only, no audio):
    ```bash
    git add data/manifests/*.csv docs/
    git commit -m "Phase 1 task 2: manifests built on the cluster"
    git push
    ```

## Part 4. Start the training (10 min)

The 16 kHz reproduction trains three models: denoising, dereverberation, both. Each is one job:
one GPU, 12 CPU cores, 32 GB RAM, 24 h booked (expected 3–12 h).

13. Submit them (they start as GPUs free up; with one GPU they run one after another):
    ```bash
    sbatch scripts/slurm/repro.sbatch denoise
    sbatch scripts/slurm/repro.sbatch dereverb
    sbatch scripts/slurm/repro.sbatch both
    ```
    Each job first writes a fixed test set (a few minutes), then trains 150,000 steps, then
    restores and scores the test set.

14. **Check they're running:**
    ```bash
    squeue -u $USER          # ST column: PD = waiting in queue, R = running
    ```

15. **Five minutes after a job starts**, read its log:
    ```bash
    tail -n 3 slurm-repro-<jobid>.out
    ```
    You'll see lines like `{"step": 400, "train/loss": ..., "perf/samples_per_s": 250.3, "perf/peak_mem_gb": 9.1}`.
    Hours to go ≈ (150000 − step) × 16 ÷ samples_per_s ÷ 3600.
    - Under 23 h: nothing to do.
    - Over 23 h: also nothing to do now; see step 17.
    - The log says `CUDA out of memory`: the job has already stopped. Resubmit it with gradient
      checkpointing (less memory, somewhat slower):
      ```bash
      sbatch scripts/slurm/repro.sbatch denoise train.grad_checkpointing=true
      ```

## Part 5. While it trains

16. Every 5,000 steps the log prints a validation line: `{"val_step": 5000, "val/fwssnr": ..., "input_baseline": {...}}`.
    `val/fwssnr` should climb above the input baseline's `fwssnr` and keep rising.
17. **If a job stops before it finishes** (time limit, node failure, you cancelled it with
    `scancel <jobid>`): submit the exact same command again. It resumes from the last checkpoint
    (saved every 5,000 steps) and continues with new examples.

## Part 6. When it ends

18. The end of the log shows the result, for example:
    ```
    denoise: fwSSNR input 7.81 -> ours 14.40   published: DSME 14.80, MP-SENet 14.22
    note-change flags: 3 of 2000
    ```
    **Pass:** denoising fwSSNR close to 14.22 or higher. **Far below** (say under 13): don't
    rerun. Send Claude the log plus `outputs/repro_16k_denoise/result.json` and
    `outputs/repro_16k_denoise/testset_test/eval_pred/summary.json`, so we find out why first.

19. **Save the results** (the training already added a line to `docs/experiments.md`):
    ```bash
    git pull
    git add docs/experiments.md
    git commit -m "Phase 1 task 5: 16 kHz reproduction results"
    git push
    ```
    Checkpoints and audio stay in `outputs/` on the cluster (they're never committed).

20. Tell Claude the three printed result lines. That closes the "reproduction in range" item of
    the phase 1 gate.

## Part 7. The other phase 1 jobs

21. **GPU pilot** (about 1 h). It can run now, with synthetic simulator ingredients:
    ```bash
    sbatch --export=ALL,SYNTHETIC=1 scripts/slurm/pilot.sbatch
    ```
    When it finishes: `git add docs/pilot.md docs/experiments.md && git commit -m "GPU pilot" && git push`.

22. **The 44.1 kHz simulator ingredients.** The listening pairs, the note-checker
    recalibration and the real-data pilot need RawStems (187.5 GB in six 31 GB zips: your
    decision) and DNS5 noise (about 39 GB). If you approve, in tmux on the login node:
    ```bash
    source scripts/slurm/env.sh
    python -m studio_sound.data.download rawstems --allow-large
    python -m studio_sound.data.download dns5_noise
    python -m studio_sound.data.manifest rawstems dns5_noise
    sbatch scripts/slurm/cpu.sbatch bash -c \
      "python scripts/make_pra_rirs.py --n 3000 --workers 16 && python -m studio_sound.data.manifest pra_rir"
    ```
    RawStems needs about 220 GB free in `$STUDIO_DATA`: the zips come one at a time and each is deleted
    after unpacking. Its real-world test set (`msr_test_set.zip`) is not downloaded with it.
    MicIRP (66 phone/mic IRs) is a manual download: put the WAVs in `$STUDIO_DATA/micirp/raw`, then
    `python -m studio_sound.data.manifest micirp`. Without it, add `sim.pools.mic_ir.datasets=[]`
    to the two commands in step 23.

23. Then:
    ```bash
    sbatch scripts/slurm/cpu.sbatch python scripts/export_sim_review.py configs/experiments/sim_review.yaml
    sbatch scripts/slurm/cpu.sbatch python -m studio_sound.eval.calibrate --config configs/experiments/sim_review.yaml --n 300
    sbatch scripts/slurm/pilot.sbatch                 # pilot again, with real ingredients
    ```
    Copy the 50 listening pairs to your computer and listen (phase 1 gate):
    ```bash
    scp -r <username>@<cluster-login-address>:<path>/studio-sound/outputs/sim_review .
    ```
    Commit `configs/eval/note_check.yaml`, `docs/pilot.md` and `data/manifests/*.csv` afterwards.
