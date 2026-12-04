#!/usr/bin/env bash
# Phase 1, task 2 on the CLUSTER: download the phase 1 datasets that are under
# 50 GB, then build the manifests. Safe to re-run: finished files are skipped,
# partial ones resume.
#
#   export STUDIO_DATA=/path/with/hundreds/of/GB
#   bash scripts/cluster_task2.sh
#
# Never downloads anything over 50 GB: RawStems and DNS5 noise only get a size
# check here. Ask the project owner before running those (commands at the end).
set -uo pipefail
cd "$(dirname "$0")/.."

: "${STUDIO_DATA:?set STUDIO_DATA to the dataset storage path first}"
echo "data root: $STUDIO_DATA"; df -h "$STUDIO_DATA" | tail -1

pip install -q -e ".[dev,download]"

# Small and medium sets (each < 50 GB; about 63 GB together).
SMALL="medley_solos demand mit_ir dns5_rir fsd50k wham_noise bs_roformer_sw"
python -m studio_sound.data.download $SMALL
status=$?

# Size check only, no download.
echo; echo "== size check for the large sets (no download) =="
python -m studio_sound.data.download rawstems --dry-run
python -m studio_sound.data.download dns5_noise --dry-run   # 9 archives, ~39 GB: docs/CLUSTER.md, part 6
python -m studio_sound.data.download micirp --dry-run       # manual: prints instructions

echo; echo "== manifests =="
python -m studio_sound.data.manifest medley_solos demand mit_ir dns5_rir fsd50k wham_noise
python -m studio_sound.data.manifest fsd50k --report-labels > data/manifests/fsd50k.labels.txt \
  && echo "label keep/drop list: data/manifests/fsd50k.labels.txt (check it by eye)"

cat <<'MSG'

Done with the automatic part. Next, by hand:
  1. Commit data/manifests/*.csv and push, so the cloud session can see them.
  2. MicIRP: download the 66 WAVs (instructions above) into $STUDIO_DATA/micirp/raw, then
       python -m studio_sound.data.manifest micirp
  3. RawStems (size unknown, probably over 50 GB): ask the owner first. Then:
       python -m studio_sound.data.download rawstems --allow-large
       python -m studio_sound.data.download dns5_noise
     and build their manifests:
       python -m studio_sound.data.manifest rawstems dns5_noise
MSG
exit $status
