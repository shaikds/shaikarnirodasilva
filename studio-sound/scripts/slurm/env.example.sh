# Cluster settings for the SLURM job files. Copy once and edit:
#   cp scripts/slurm/env.example.sh scripts/slurm/env.sh && nano scripts/slurm/env.sh
# env.sh is not committed (it's in .gitignore), so `git pull` never overwrites it.

# 1. Modules, only if your cluster uses them (list them with: module avail)
# module load cuda/12.4

# 2. The Python environment made in docs/CLUSTER.md step 5
source "$HOME/miniforge3/etc/profile.d/conda.sh"
conda activate studio

# 3. Big storage for datasets and caches (hundreds of GB; not your home folder)
export STUDIO_DATA=/path/to/big/storage/studio_data
export HF_HOME="$STUDIO_DATA/.hf_cache"
