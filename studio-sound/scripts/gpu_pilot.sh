#!/usr/bin/env bash
# Phase 1, task 6: one-hour GPU pilot on ONE RTX 4090 (cluster or rented server).
#
#   export STUDIO_DATA=/path/to/datasets
#   bash scripts/gpu_pilot.sh                 # ~1 h: sweep + simulator + 20 min end-to-end training
#   SYNTHETIC=1 bash scripts/gpu_pilot.sh     # no noise/RIR manifests yet: synthetic ingredients
#
# Needs: the BS-RoFormer-SW checkpoint + its YAML in $STUDIO_DATA/bs_roformer_sw/raw
# (python -m studio_sound.data.download bs_roformer_sw), and for real data the manifests
# from scripts/cluster_task2.sh. Writes docs/pilot.md and outputs/gpu_pilot/pilot.json;
# commit docs/pilot.md afterwards.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${STUDIO_DATA:?set STUDIO_DATA}"
CFG=configs/experiments/gpu_pilot.yaml
CKPT=${CKPT:-$STUDIO_DATA/bs_roformer_sw/raw}

python -c "import torch; assert torch.cuda.is_available(), 'no GPU'; print(torch.cuda.get_device_name(0))"
[ -e "$CKPT" ] || { echo "no checkpoint at $CKPT: python -m studio_sound.data.download bs_roformer_sw"; exit 1; }

# 1. what does the checkpoint contain? (architecture, STFT, which keys are dropped)
mkdir -p outputs/gpu_pilot
python -m studio_sound.models.pretrained "$CKPT" | tee outputs/gpu_pilot/sw_checkpoint_report.json

# 2. the pilot itself (one GPU)
EXTRA=()
[ "${SYNTHETIC:-0}" = 1 ] && EXTRA+=(--synthetic)
CUDA_VISIBLE_DEVICES=${CUDA_VISIBLE_DEVICES:-0} python scripts/gpu_pilot.py "$CFG" model.pretrained="$CKPT" "${EXTRA[@]}" "$@"

echo "done: review docs/pilot.md, then: git add docs/pilot.md && git commit -m 'GPU pilot results' && git push"
