#!/usr/bin/env bash
# Any CPU-only command as a job. Submit from the studio-sound folder, e.g.
#   sbatch scripts/slurm/cpu.sbatch python scripts/make_pra_rirs.py --n 3000 --workers 16
#SBATCH --job-name=cpu
#SBATCH --cpus-per-task=16
#SBATCH --mem=32G
#SBATCH --time=04:00:00
#SBATCH --output=slurm-%x-%j.out
set -euo pipefail
source scripts/slurm/_common.sh
"$@"
