#!/usr/bin/env bash
# 16 kHz reproduction run (phase 1 task 5), one GPU. Submit from the studio-sound folder:
#   sbatch scripts/slurm/repro.sbatch denoise          (or dereverb, both)
#   sbatch scripts/slurm/repro.sbatch denoise train.grad_checkpointing=true   # if out of GPU memory
# Add -p PARTITION / -A ACCOUNT if your cluster needs them. Re-submitting resumes from the last checkpoint.
#SBATCH --job-name=repro
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=12
#SBATCH --mem=32G
#SBATCH --time=24:00:00
#SBATCH --output=slurm-%x-%j.out
set -euo pipefail
source scripts/slurm/_common.sh
bash scripts/run_repro.sh "$@"
