#!/bin/bash -l
#SBATCH --job-name=coordinate
#SBATCH --output=logs/coordinate-%A_%a.out
#SBATCH --error=logs/coordinate-%A_%a.err
set -euo pipefail
cd "${CAMPAIGN_ROOT:?}"
scripts="$CAMPAIGN_ROOT/source/scripts/leonardo"
source "$scripts/config.sh"
load_campaign_python
export TMPDIR="${SLURM_TMPDIR:-/tmp}"
sha256sum --quiet -c implementation.sha256
srun --ntasks=1 --cpus-per-task="$SLURM_CPUS_PER_TASK" --cpu-bind=verbose --distribution=block:block --hint=nomultithread \
    python "$scripts/job.py" "$1" "$2" "${SLURM_ARRAY_TASK_ID:?}"
