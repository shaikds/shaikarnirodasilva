#!/usr/bin/env bash
# GPU pilot (phase 1 task 6), one GPU, about 1 hour. Submit from the studio-sound folder:
#   sbatch scripts/slurm/pilot.sbatch                  # needs the RawStems + DNS5 noise manifests
#   sbatch --export=ALL,SYNTHETIC=1 scripts/slurm/pilot.sbatch   # before those exist
#SBATCH --job-name=pilot
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=32G
#SBATCH --time=03:00:00
#SBATCH --output=slurm-%x-%j.out
set -euo pipefail
source scripts/slurm/_common.sh
bash scripts/gpu_pilot.sh "$@"
