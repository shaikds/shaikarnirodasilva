#!/usr/bin/env bash
# Phase 1, task 5: DSME-protocol reproduction at 16 kHz on ONE GPU (cluster).
#
#   export STUDIO_DATA=/path/to/datasets
#   bash scripts/run_repro.sh denoise      # needs manifests: medley_solos, demand
#   bash scripts/run_repro.sh dereverb     # needs manifests: medley_solos, dns5_rir
#   bash scripts/run_repro.sh both
#   bash scripts/run_repro.sh denoise train.grad_checkpointing=true   # extra settings go to training
#
# Steps: fixed test set → train (150k steps, resumes if interrupted) → restore the
# test set → score it → compare with the published numbers.
# This is a long job: ask the project owner before starting it (CLAUDE.md).
set -euo pipefail
cd "$(dirname "$0")/.."
TASK=${1:?usage: run_repro.sh denoise|dereverb|both [key=value ...]}
shift
CFG=configs/experiments/repro_16k_${TASK}.yaml
OUT=outputs/repro_16k_${TASK}
N_TEST=${N_TEST:-2000}
: "${STUDIO_DATA:?set STUDIO_DATA}"

need() { for m in "$@"; do [ -f "data/manifests/$m.csv" ] || { echo "missing data/manifests/$m.csv (run scripts/cluster_task2.sh)"; exit 1; }; done; }
case $TASK in
  denoise)  need medley_solos demand ;;
  dereverb) need medley_solos dns5_rir ;;
  both)     need medley_solos demand dns5_rir ;;
  *) echo "unknown task $TASK"; exit 1 ;;
esac

python -c "import torch; assert torch.cuda.is_available(), 'no GPU'; print(torch.cuda.get_device_name(0))"

# 1. fixed test set (Medley-solos-DB test split, DEMAND/DNS test splits), same for every model
[ -d "$OUT/testset_test/degraded" ] || python scripts/make_testset.py "$CFG" --n "$N_TEST" --split test

# 2. train from scratch (Lightning; resumes from $OUT/ckpt_last.ckpt)
python -m studio_sound.train.train "$CFG" "$@"

# 3. restore the test set and score it
python -m studio_sound.infer --ckpt "$OUT/ckpt_best.ckpt" --in "$OUT/testset_test/degraded" --out "$OUT/testset_test/pred"
python -m studio_sound.eval --pred "$OUT/testset_test/pred" --ref "$OUT/testset_test/clean" \
  --input "$OUT/testset_test/degraded" --out "$OUT/testset_test/eval_pred"
python -m studio_sound.eval --pred "$OUT/testset_test/degraded" --ref "$OUT/testset_test/clean" \
  --out "$OUT/testset_test/eval_input"

python - "$OUT" "$TASK" <<'PY'
import json, sys
out, task = sys.argv[1], sys.argv[2]
p = json.load(open(f"{out}/testset_test/eval_pred/summary.json"))
i = json.load(open(f"{out}/testset_test/eval_input/summary.json"))
ref = {"denoise": "DSME 14.80, MP-SENet 14.22", "dereverb": "DSME 12.15", "both": "(no published number in the brief)"}[task]
print(f"\n{task}: fwSSNR input {i['mean_fwssnr']:.2f} -> ours {p['mean_fwssnr']:.2f}   published: {ref}")
print(f"note-change flags: {p.get('note_flagged')} of {p['n_clips']}")
PY
echo "Add the line above to docs/experiments.md (train.py already logged the validation numbers)."
