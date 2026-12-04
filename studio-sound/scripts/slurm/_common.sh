# Sourced by the .sbatch files: go to the project folder and load env.sh.
cd "${SLURM_SUBMIT_DIR:-.}"
[ -f pyproject.toml ] || { echo "submit from the studio-sound folder (where pyproject.toml is)"; exit 1; }
[ -f scripts/slurm/env.sh ] || { echo "missing scripts/slurm/env.sh: cp scripts/slurm/env.example.sh scripts/slurm/env.sh and edit it"; exit 1; }
source scripts/slurm/env.sh
: "${STUDIO_DATA:?STUDIO_DATA is not set in scripts/slurm/env.sh}"
echo "job $SLURM_JOB_ID on $(hostname), $(date), git $(git rev-parse --short HEAD)"
nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null || true
