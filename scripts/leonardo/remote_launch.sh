#!/bin/bash
# Runs on a LEONARDO login node (called from the Mac by launch_from_mac.sh).
#   bash scripts/leonardo/remote_launch.sh test|full [new|resume]
# "new" creates a fresh campaign folder on $SCRATCH; "resume" re-submits the
# latest campaign of the same mode, reusing every task that already finished.
# The campaign pointer is set before returning, so the Mac watcher never sees
# an older campaign; preparation and submission continue in the background.
# Log: ~/COORDINATE-2.0/logs/launch-<mode>.log
set -uo pipefail
cd "$(dirname "$0")/../.."
MODE="${1:?test|full}"; WHAT="${2:-new}"
[[ "$MODE" == test || "$MODE" == full ]] || { echo "Usage: $0 test|full [new|resume]" >&2; exit 2; }
mkdir -p logs campaigns
latest="campaigns/latest-$MODE"

if [[ "$WHAT" == submit ]]; then
    CAMPAIGN_ROOT="${3:?}"
    exec >> "logs/launch-$MODE.log" 2>&1
    echo "=== launch $MODE $(date): $CAMPAIGN_ROOT"
    export CAMPAIGN_ROOT
    export SBATCH_ACCOUNT="${SBATCH_ACCOUNT:?}"
    export COORDINATE_GIT_REVISION="${COORDINATE_GIT_REVISION:-$(cat source_revision.txt 2>/dev/null || echo unknown)}"
    if bash scripts/leonardo/submit_10x.sh "$MODE"; then
        echo "=== submitted $(date)"
    else
        echo "!!! submission failed $(date)"
        touch "$CAMPAIGN_ROOT/launch_failed"
        exit 1
    fi
    exit 0
fi

case "$WHAT" in
    new) CAMPAIGN_ROOT="$SCRATCH/coordinate-$MODE-$(date +%Y%m%d-%H%M)"
         printf '%s\n' "$CAMPAIGN_ROOT" > "$latest" ;;
    resume) [[ -s "$latest" ]] || { echo "No previous $MODE campaign to resume." >&2; exit 1; }
            CAMPAIGN_ROOT="$(cat "$latest")" ;;
    *) echo "Usage: $0 test|full [new|resume]" >&2; exit 2 ;;
esac
mkdir -p "$CAMPAIGN_ROOT"
rm -f "$CAMPAIGN_ROOT/launch_failed" "$CAMPAIGN_ROOT/jobs.txt"
echo "Campaign: $CAMPAIGN_ROOT"
nohup bash "$0" "$MODE" submit "$CAMPAIGN_ROOT" > /dev/null 2>&1 < /dev/null &
