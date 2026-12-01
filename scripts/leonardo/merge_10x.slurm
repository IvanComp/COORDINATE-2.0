#!/bin/bash -l
#SBATCH --job-name=coordinate-merge
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --mem=8G
#SBATCH --time=02:00:00
#SBATCH --output=logs/merge-%j.out
#SBATCH --error=logs/merge-%j.err
set -euo pipefail
cd "${CAMPAIGN_ROOT:?}"
scripts="$CAMPAIGN_ROOT/source/scripts/leonardo"
source "$scripts/config.sh"
load_campaign_python
python "$scripts/merge_reps.py" "$1"
for rq in RQ1 RQ2 RQ3; do
    python "$CAMPAIGN_ROOT/source/Paper Results/stats_analysis.py" --rq "$rq" \
        --runs "$CAMPAIGN_ROOT/merged/$rq/runs.csv" --out "$CAMPAIGN_ROOT/merged/stats/$rq"
done
for suite in RQ1 RQ2 RQ3 RQ4 FAULTS; do
    python "$scripts/rank_tests.py" "$suite" "$CAMPAIGN_ROOT/merged/$suite/runs.csv" \
        "$CAMPAIGN_ROOT/merged/stats/$suite" --reps "$1"
done
python "$scripts/rank_tests.py" FAULTS "$CAMPAIGN_ROOT/merged/FAULTS/by_phase.csv" \
    "$CAMPAIGN_ROOT/merged/stats/FAULTS/by_phase" --reps "$1" --by-phase
