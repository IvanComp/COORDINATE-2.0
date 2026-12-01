#!/bin/bash
# Runs on the Mac: copies the merged results and the Slurm logs of the latest
# campaign back from LEONARDO, keeps a copy in $WORK (scratch is purged), then
# regenerates the paper figures and tables.
#   bash scripts/leonardo/fetch_results.sh test|full
# Results land in results/leonardo-<mode>-<date>/ (merged/, logs/, figures/).
set -uo pipefail
cd "$(dirname "$0")/../.."
source scripts/leonardo/ssh_helper.sh
MODE="${1:-full}"
root=$(lssh "cat $REMOTE_DIR/campaigns/latest-$MODE" 2>/dev/null) || { echo "Nessuna campagna $MODE su Leonardo."; exit 1; }
name="$(basename "$root")"
DEST="results/leonardo-${name#coordinate-}"
mkdir -p "$DEST"
echo "Campagna: $root"
echo "Copio in: $DEST"
if lssh "test -f '$root/merged/campaign_manifest.json'"; then
  LSSH_LIMIT=900 lssh "mkdir -p \$WORK/coordinate-results && rsync -a '$root/merged/' \"\$WORK/coordinate-results/$name/\"" \
    && echo "Copia di sicurezza su Leonardo: \$WORK/coordinate-results/$name"
  limit 3600 rsync -a -e "ssh ${SSHOPTS[*]}" "$U@$HOST:$root/merged/" "$DEST/merged/" || { echo "Copia dei risultati fallita."; exit 1; }
  merged=1
else
  echo "Il merge non e' ancora disponibile: copio solo i log."
  merged=0
fi
limit 1800 rsync -a -e "ssh ${SSHOPTS[*]}" "$U@$HOST:$root/logs/" "$DEST/logs/" || true
lssh "cat $REMOTE_DIR/logs/launch-$MODE.log" > "$DEST/launch.log" 2>/dev/null || true
printf '%s\n' "$DEST" > "results/latest-leonardo-$MODE.txt"
if [ "$merged" = 1 ]; then
  bash scripts/make_figures.sh "$DEST/merged" "$DEST/figures" || { echo "Generazione dei grafici fallita."; exit 2; }
fi
echo "Fatto: $DEST"
