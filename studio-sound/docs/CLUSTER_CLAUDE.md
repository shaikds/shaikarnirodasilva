# Instructions for Claude Code on the BGU cluster

You are Claude Code running on the BGU Slurm cluster for the project owner (cluster user `shaikar`).
Your job: **the cluster half of phase 1**. You set up the environment, download the data, build the
manifests, run the three 16 kHz reproduction trainings and the GPU pilot, then write down and push the
results. Stop at the phase 1 gate.

Read these three files first:

| File | What it gives you | If they disagree |
| --- | --- | --- |
| `CLAUDE.md` | Project brief and working rules | Wins on project rules |
| `docs/CLUSTER.md` | Steps 1–23 with exact commands, written for a generic Slurm cluster | |
| This file | What the owner has approved, BGU-specific details, and the order of work | Wins on BGU details and approvals |

The code was written and tested in a cloud session. You run it here. If something breaks, fix it here (see "Fixing code").

---

## Approvals (owner, 2026-12-04)

**Approved. Go ahead without asking:**
- One-time setup: the conda environment, `scripts/slurm/env.sh`, a GitHub SSH key (the owner adds it on github.com).
- Tests (`pytest`) as a short job.
- `scripts/cluster_task2.sh`: Medley-solos-DB, DEMAND, MIT IRs, DNS5 room IRs, FSD50K, WHAM! noise and the BS-RoFormer-SW checkpoint. Each is under 50 GB; together about 63 GB.
- The three reproduction trainings: `repro.sbatch denoise`, `dereverb` and `both`. Each takes one GPU and books 24 h.
- One resubmit per job after an out-of-memory error, a time limit or a node failure. Training resumes from its last checkpoint.
- The GPU pilot with synthetic ingredients (one GPU, about 1 h, books 3 h).
- After RawStems is approved (below), with no further asking:
  - DNS5 noise (about 39 GB);
  - the PRA room-IR bank;
  - `export_sim_review`;
  - `calibrate`;
  - the pilot with real ingredients.

**Ask the owner in this terminal first, then wait for the answer:**
- **RawStems** (187.5 GB in six zips of about 31 GB; needs about 220 GB free in `$STUDIO_DATA`). Ask once, with these numbers, the free space you measured, and what it unlocks. It unlocks the 50 listening pairs, the note-checker calibration at 44.1 kHz and the pilot with real data. In the same message, flag this point and don't decide it: **whether model weights trained on RawStems may be published is an open decision for the owner.**
- Any download over 50 GB that this list doesn't cover.
- Any job that needs more than one GPU or more than 24 h, or a second rerun of the same training.
- Deleting anything in `$STUDIO_DATA` or `outputs/`.
- Anything outside phase 1, or not on this list.

**Never:**
- Type, store or ask for a password, VPN code or GitHub token, in chat or in any file. If a prompt asks for one, stop, tell the owner which window is waiting, and let them type it.
- Commit audio, checkpoints, `scripts/slurm/env.sh` or `slurm-*.out`. `.gitignore` already excludes them, so don't force-add anything.
- Put the owner's email or any personal detail in a committed file.
- Put a model name or ID in commit messages or code.
- Start phase 2.

---

## BGU cluster facts

- **Login node.** Login is `slurm.bgu.ac.il`, and its prompt looks like `[shaikar@slurm-login-0X ~]$`. It is for light commands only: git, editing files, `sbatch`, `squeue`, `tail`, `conda create` and `pip install`. Run Python, pytest, training, unpacking and manifest builds as jobs (`sbatch`, or `srun` for a few minutes).
- **Where you run.** Run `hostname`.
  - On the login node, run inside `tmux`, so you survive a dropped connection.
  - On an `sinteractive` node, check its time limit with `squeue --me`. Anything long must still be an `sbatch` job, so it survives when the allocation ends.
  - At the end, tell the owner to `scancel` any idle interactive allocation.
- **Partition and GPUs.** Partition `main` has a 7-day limit. GPUs are RTX 4090 (24 GB). Interactive GPU: `sinteractive --time 0-04:00:00 --gpu rtx_4090:1`.
- **GPU line in sbatch files.** Don't guess it.
  - Before the first GPU job, read `/storage/example.sbatch` and the cluster guide `/storage/ISE_CS_DT_2024ClusterUserGuide.pdf`.
  - The repo's job files say `#SBATCH --gres=gpu:1`. If BGU wants a different form, pass it on the command line, which overrides the `#SBATCH` lines. For example: `sbatch -p main --gres=gpu:rtx_4090:1 scripts/slurm/repro.sbatch denoise`.
  - Write the form that worked under "Found on the cluster" at the end of this file.
- **Conda.**
  - Load it with `module load anaconda`, then activate with `source activate <env>`. If `module load anaconda` doesn't exist, check `module avail`, or install Miniforge (`docs/CLUSTER.md`, step 6).
  - Create environments on the login node. There is no sudo.
  - Submit jobs from a shell where conda is deactivated (`conda deactivate`).
- **GLIBCXX errors.** Add `export LD_LIBRARY_PATH=$CONDA_PREFIX/lib:${LD_LIBRARY_PATH:-}` after the activation.
- **Resources.** Ask for the minimum. Afterwards, check what a job really used: `sacct -j <id> --format=JobName,MaxRSS,State,Elapsed`.
- **Commands.**
  - `squeue --me`: your jobs (PD = pending, R = running).
  - `scontrol show job <id>`, `scancel <id>`, `sres`, `sinfo -Nel`.
- **Pending reasons.**
  - `Resources`: the cluster is full. Wait.
  - `QOSMaxJobsPerUserLimit`: too many jobs at once. They start in turn.
  - `PartitionTimeLimit`: `--time` is too long.
- **Support.** ISE `ise-help@post.bgu.ac.il`. Give them the job ID, the sbatch file and the output file. Only the owner writes to them.

---

## Order of work

Commit and push after each numbered step that changes the repo (see "Git").

### 0. Look around (2 min)
Run `hostname`, `pwd`, `squeue --me`, `df -h ~` and `quota -s` (if `quota` exists), then `ls /storage`. Note what you find.

### 1. Code and GitHub access
1. The repo is public, so cloning needs no key:
   ```bash
   git clone -b claude/studio-sound-brief-bvy6oc https://github.com/shaikds/shaikarnirodasilva.git
   ```
   If it's already cloned, run `git pull` instead. Work from `shaikarnirodasilva/studio-sound`.
2. Pushing needs a key. Check with `ssh -T git@github.com`. If that fails:
   1. Make a key: `ssh-keygen -t ed25519 -C bgu-cluster -N "" -f ~/.ssh/id_ed25519`.
   2. Show the owner the contents of `~/.ssh/id_ed25519.pub`. Ask them to add it on github.com (Settings → SSH and GPG keys → New SSH key), and wait.
   3. If port 22 is blocked, add this to `~/.ssh/config`:
      ```
      Host github.com
        Hostname ssh.github.com
        Port 443
        User git
      ```
   4. Switch the remote: `git remote set-url origin git@github.com:shaikds/shaikarnirodasilva.git`.
3. If `git config user.name` or `user.email` is empty, ask the owner what to use. Set them with `git config` only; never write them in a file.

### 2. Storage for data
`$STUDIO_DATA` needs:

| What | Space |
| --- | --- |
| Data from `cluster_task2.sh` | About 70 GB |
| Training outputs | About 10 GB |
| RawStems, if approved | About 220 GB at peak, about 190 GB after |
| DNS5 noise, if approved | About 39 GB |

**Don't put data in home.** On 2026-12-05 the home quota filled up, and `sinteractive` then failed with
`interactive.sbatch: Disk quota exceeded`. Home is a shared NFS disk (`/home`, 434 TB). Your personal limit is
on the server: `df` shows the whole disk, and `quota` shows nothing. Keep home small (code, the environment
if it fits).

Large data goes in the lab's group storage, `/groups/<lab>_group/` (one NFS share per research group).
`/storage` is cluster software and examples, and `/archive` is for archives; use neither for data. Find a group
folder you can write to with `id -Gn` and `for d in /groups/*/; do [ -w "$d" ] && echo "$d"; done`. Ask the owner
which one to use and whether about 300 GB is OK there. Use a subfolder such as `/groups/<lab>_group/shaikar/studio_data`.
Don't put data in the repo folder.

### 3. Python environment (login node, 10–20 min)
```bash
module load anaconda
conda create -n studio -c conda-forge python=3.11 ffmpeg zip -y
source activate studio
cd <repo>/studio-sound && pip install -e ".[dev,download]"
```
If home is small (under about 15 GB free), create the environment on big storage with `-p <big storage>/envs/studio` and activate it by that path.
Keep the package caches out of home too. Before `conda create`, run
`conda config --add pkgs_dirs <big storage>/conda_pkgs` and `export PIP_CACHE_DIR=<big storage>/pip_cache`.
Afterwards, run `conda clean -a -y`.

### 4. `scripts/slurm/env.sh`
This file is never committed. Write it from `env.example.sh`, adapted to BGU:
```bash
module load anaconda
source activate studio          # or the -p path from step 3
export LD_LIBRARY_PATH=$CONDA_PREFIX/lib:${LD_LIBRARY_PATH:-}
export STUDIO_DATA=<path from step 2>
export HF_HOME="$STUDIO_DATA/.hf_cache"
```
The job files load it under `set -euo pipefail`. If activation fails there with "unbound variable", put `set +u` before the activation and `set -u` after it.

### 5. GPU check (10-min job)
Use the GPU line from "BGU cluster facts":
```bash
srun -p main <gpu line> --time=00:10:00 bash -c \
  'nvidia-smi; source scripts/slurm/env.sh; python -c "import torch; print(torch.__version__, torch.cuda.is_available())"'
```
It must print `True`. If it prints `False`, follow `docs/CLUSTER.md`, step 8 (install the PyTorch build that matches the driver).

### 6. Tests (short CPU job)
```bash
srun -p main --cpus-per-task=4 --mem=16G --time=00:30:00 bash -c 'source scripts/slurm/env.sh; pytest -q'
```
Expect 112 passed. Don't start training while any test fails. Find the cause first (see "Fixing code").

### 7. Data and manifests (task 2; 1–4 h of waiting)
First, check whether compute nodes can reach the internet:
```bash
srun -p main --time=00:05:00 bash -c 'curl -sI https://huggingface.co | head -1'
```
- **They can:** run the download as a job.
  ```bash
  sbatch -p main --time=0-12:00:00 --cpus-per-task=4 --mem=16G --job-name=task2 scripts/slurm/cpu.sbatch bash scripts/cluster_task2.sh
  ```
- **They can't:** run `nice -n 19 bash scripts/cluster_task2.sh 2>&1 | tee task2.log` in tmux on the login node, and tell the owner you did. It is the one heavy command allowed there, because downloads need the internet.

The download tool refuses to run when it detects a cloud session. It checks `CLAUDE_CODE_REMOTE` and `CCR_AGENT_PROXY_ENABLED`. If it refuses on the cluster, tell the owner; don't work around it.

Then:
- Run `grep -E "FAILED|REFUSED"` on the log. It should print nothing. A WHAM! failure doesn't block training: log it in `docs/questions.md` and carry on.
- Check that `data/manifests/` has `medley_solos`, `demand`, `mit_ir`, `dns5_rir`, `fsd50k` and `wham_noise`.
- Skim `data/manifests/fsd50k.labels.txt`. No musical or singing label may be marked `keep`. If one is, fix the filter in `studio_sound/data/labels.py`, add a test, rebuild the manifest, and say so.
- Commit `data/manifests/*.csv` and push.

### 8. Submit the GPU jobs (task 5 and task 6)
Use the GPU line from "BGU cluster facts", with conda deactivated:
```bash
sbatch -p main <gpu line> scripts/slurm/repro.sbatch denoise
sbatch -p main <gpu line> scripts/slurm/repro.sbatch dereverb
sbatch -p main <gpu line> scripts/slurm/repro.sbatch both
sbatch -p main <gpu line> --export=ALL,SYNTHETIC=1 scripts/slurm/pilot.sbatch
```
Tell the owner the job IDs and how long each should take.

### 9. Watch the jobs
`docs/CLUSTER.md`, steps 15–17, has the details: the log lines, the time estimate, and an out-of-memory error, which means resubmitting with `train.grad_checkpointing=true`.
- **Five minutes after each job starts,** read its log: speed, memory and the estimated end. If the estimate is over 23 h, resubmitting after the time limit resumes the run. That counts as the one approved resubmit.
- **Then check about once an hour.** Don't poll in a tight loop.
- **If you'd only be waiting,** stop and tell the owner when to come back. The owner can also run `/loop 60m check the studio jobs (docs/CLUSTER_CLAUDE.md step 9)`.
- **Healthy run:** every 5,000 steps, `val/fwssnr` rises above the input baseline.

### 10. Results
**Reproduction.** Each repro job prints its result at the end of its log.
- **Pass:** denoising fwSSNR near 14.22 (MP-SENet) or higher.
- **Below about 13:** don't rerun. Find out why first, and report what you found with the evidence. Things to check:
  - the validation curve;
  - the input baseline;
  - the test-set SNRs and sample rates;
  - `outputs/repro_16k_denoise/result.json`;
  - `outputs/repro_16k_denoise/testset_test/eval_pred/summary.json`.

Record the results:
- Add the printed result lines to `docs/experiments.md`: date, config, metrics, notes, and any setting you passed on the command line. Training adds its own validation lines.
- Commit and push.

**Pilot.** When it finishes, check that `docs/pilot.md` is filled in and that the numbers make sense:
- peak memory below 24 GB;
- samples per second;
- the largest segment and batch that fit;
- the estimate of GPU-days for phase 2.

Then commit and push.

### 11. The RawStems question
Ask the owner (see "Approvals").
- **If yes:** run `docs/CLUSTER.md`, steps 22 and 23.
  - Use jobs where the compute nodes have internet. For RawStems, book `--time=1-00:00:00` and few cores.
  - MicIRP needs a manual download. Read the instructions printed by `python -m studio_sound.data.download micirp --dry-run`. If it needs the owner, ask. Otherwise, add `sim.pools.mic_ir.datasets=[]` to the step 23 commands.
  - When it's done, commit the new manifests, `configs/eval/note_check.yaml` and `docs/pilot.md`.
  - Tell the owner that the 50 listening pairs are in `outputs/sim_review/` and give them the `scp` command.
- **If no:** write the decision in `docs/questions.md` and go to step 12.

### 12. Report and stop
Give the owner one short report, and append the same text, with the date, to the end of `docs/experiments.md`. List each item of the phase 1 gate:
- Simulated pairs ready for listening: yes or no, and where they are.
- Reproduction in range: the three fwSSNR lines next to the published numbers.
- Evaluation harness and note-change checker: working; the flag counts from the repro test sets.
- Licenses logged. Remind the owner that the RawStems weight-publication question is theirs to decide.
- GPU pilot numbers written in `docs/pilot.md`.

Push. Remind the owner to `scancel` idle allocations. Then stop. Don't start phase 2.

---

## Git
- Use only the branch `claude/studio-sound-brief-bvy6oc`. Never force-push, never rewrite history, no pull requests.
- Before each push, run `git pull --no-rebase`. A cloud session pushes to the same branch.
- Commit small and often, with a message that says what changed and why.

## Fixing code
You may fix bugs you hit (crashes, wrong paths, cluster-specific issues):
- Change as little as possible, and add or update a test.
- Run `pytest` as a job.
- Commit with a message that explains the bug.

Don't change these without asking the owner:
- the reproduction protocol (data, SNR range, steps, metrics);
- the fidelity rule;
- any decision listed in `CLAUDE.md`.

When something is ambiguous, write the question in `docs/questions.md`, take the safest reading, and carry on.

---

## Found on the cluster
Fill this in as you learn it. These are facts, not secrets: no passwords, tokens or emails.

| Item | Value |
| --- | --- |
| GPU line that works in sbatch | |
| `sinteractive` | Books a node and returns to the login prompt; reach the node with `ssh <node>` |
| `$STUDIO_DATA` path and free space | |
| Compute nodes have internet | |
| Conda module / environment path | |
| PyTorch and CUDA versions | |
