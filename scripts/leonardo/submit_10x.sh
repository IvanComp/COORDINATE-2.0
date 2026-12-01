#!/usr/bin/env bash
set -euo pipefail
export MODE="${1:-test}"
case "$MODE" in
    full) reps=10; aux_shards=8 ;;
    test) reps=2; aux_shards=4; AUX_TIME=00:30:00; RQ1_SHARDS=1; RQ3_SHARDS=1; RQ1_TIME=00:30:00; RQ3_TIME=00:30:00
          export RQ1_SHARDS RQ3_SHARDS RQ1_TIME RQ3_TIME ;;
    *) echo "Usage: $0 test|full" >&2; exit 2 ;;
esac
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"
: "${SBATCH_ACCOUNT:?Set SBATCH_ACCOUNT to your CINECA project account}"
for value in "$RQ1_SHARDS" "$RQ3_SHARDS" "$RQ1_MAX_NODES" "$RQ3_MAX_NODES" "$AUX_MAX_NODES"; do
    [[ "$value" =~ ^[1-9][0-9]*$ ]] || { echo "Shard and node counts must be positive integers." >&2; exit 2; }
done
(( RQ1_SHARDS <= 100 && RQ3_SHARDS <= 31 )) || { echo "Too many shards." >&2; exit 2; }
export CAMPAIGN_ROOT RQ1_SHARDS RQ3_SHARDS
bash -l "$REPO_DIR/scripts/leonardo/prepare_campaign.sh"
[[ "$(cat "$CAMPAIGN_ROOT/layout")" == "$MODE $RQ1_SHARDS $RQ3_SHARDS" ]] ||
    { echo "Use the prepared layout or a new CAMPAIGN_ROOT." >&2; exit 2; }
cd "$CAMPAIGN_ROOT"
scripts="$CAMPAIGN_ROOT/source/scripts/leonardo"
common=(--account="$SBATCH_ACCOUNT" --partition=dcgp_usr_prod --qos=normal)
node=(--nodes=1 --ntasks=1 --exclusive --hint=nomultithread --mem=0 --cpus-per-task=2)
rq1=$(sbatch --parsable "${common[@]}" "${node[@]}" --time="$RQ1_TIME" \
    --array="0-$((reps*RQ1_SHARDS-1))%$RQ1_MAX_NODES" "$scripts/campaign_10x.slurm" rq1 "$reps")
timed=$(sbatch --parsable "${common[@]}" "${node[@]}" --time="$RQ3_TIME" \
    --array="0-$((reps*RQ3_SHARDS-1))%$RQ3_MAX_NODES" "$scripts/campaign_10x.slurm" timed "$reps")
aux=$(sbatch --parsable "${common[@]}" "${node[@]}" --time="$AUX_TIME" \
    --array="0-$((reps*aux_shards-1))%$AUX_MAX_NODES" "$scripts/campaign_10x.slurm" aux "$reps")
merge=$(sbatch --parsable "${common[@]}" --dependency="afterok:${rq1%%;*}:${timed%%;*}:${aux%%;*}" --kill-on-invalid-dep=yes \
    "$scripts/merge_10x.slurm" "$reps")
printf 'RQ1: %s\nRQ3/RQ4: %s\nRQ2/Faults: %s\nMerge: %s\nCampaign: %s\n' "$rq1" "$timed" "$aux" "$merge" "$CAMPAIGN_ROOT"
printf '%s\n' "${rq1%%;*}" "${timed%%;*}" "${aux%%;*}" "${merge%%;*}" > "$CAMPAIGN_ROOT/jobs.txt"
