#!/bin/bash
# Runs on LEONARDO. Prints the state of the latest campaign of a mode.
#   bash scripts/leonardo/status.sh test|full            human-readable report
#   bash scripts/leonardo/status.sh test|full --machine  one line for the Mac watcher:
#     <phase> <jobs in queue> <tasks done> <tasks total> <campaign root>
#   phase: preparing | running | merged | failed | missing
cd "$(dirname "$0")/../.."
MODE="${1:?test|full}"; MACHINE="${2:-}"
latest="campaigns/latest-$MODE"
if [[ ! -s "$latest" ]]; then
    [[ -n "$MACHINE" ]] && echo "missing 0 0 0 -" || echo "No $MODE campaign has been launched yet."
    exit 0
fi
root="$(cat "$latest")"
queued=0
if [[ -s "$root/jobs.txt" ]]; then
    # %F is the array master id, so it matches the ids saved at submission even
    # after finished jobs have left the controller (squeue -j would then fail).
    queued=$(squeue --me -h -o "%F" 2>/dev/null | grep -cxFf "$root/jobs.txt")
fi
done_count=$(find "$root/tasks" -name done.json 2>/dev/null | wc -l)
total=0
if [[ -s "$root/layout" ]]; then
    read -r mode rq1 rq3 < "$root/layout"
    if [[ "$mode" == full ]]; then reps=10; aux=8; else reps=2; aux=4; fi
    total=$(( reps * (rq1 + rq3 + aux) ))
fi
if [[ -f "$root/merged/campaign_manifest.json" ]]; then phase=merged
elif [[ -f "$root/launch_failed" ]]; then phase=failed
elif [[ ! -s "$root/jobs.txt" ]]; then phase=preparing
elif (( queued > 0 )); then phase=running
else phase=failed
fi
if [[ -n "$MACHINE" ]]; then
    echo "$phase $queued $done_count $total $root"
    exit 0
fi
echo "Campagna:          $root"
echo "Stato:             $phase"
echo "Task completati:   $done_count su $total"
echo "Job in coda/esec.: $queued"
if [[ -s "$root/jobs.txt" ]]; then
    echo
    echo "== Job della campagna (squeue)"
    squeue --me -o "%F|%.18i %.10P %.16j %.8T %.10M %.10l %R" 2>/dev/null |
        awk -F'|' 'NR==FNR {ids[$1]; next} FNR==1 || ($1 in ids) {print $2}' "$root/jobs.txt" - | head -25
    echo
    echo "== Esito per array (sacct)"
    sacct -X -n -j "$(paste -sd, "$root/jobs.txt")" -o JobName%18,State%14 2>/dev/null | sort | uniq -c
fi
echo
echo "== Ultime righe del lancio"
tail -n 8 "logs/launch-$MODE.log" 2>/dev/null
if [[ "$phase" == failed ]]; then
    echo
    echo "== Ultimi errori nei log Slurm"
    ls -t "$root"/logs/*.err 2>/dev/null | head -3 | while read -r f; do
        [[ -s "$f" ]] && { echo "-- $f"; tail -n 5 "$f"; }
    done
fi
