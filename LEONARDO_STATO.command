#!/bin/bash
# Doppio clic: stato delle campagne su Leonardo (job, task completati, errori).
cd "$(dirname "$0")"
source scripts/leonardo/ssh_helper.sh
ensure_access || { echo "Premi Invio per chiudere."; read; exit 1; }
for mode in full test; do
  echo; echo "================ Campagna $mode"
  LSSH_LIMIT=90 lssh "bash $REMOTE_DIR/scripts/leonardo/status.sh $mode"
done
echo; echo "== Attesa sul Mac:"; pgrep -fl wait_and_fetch.sh || echo "nessuna (riavviala con LEONARDO_RIAVVIA_ATTESA.command)"
tail -n 3 results/watcher-*.log 2>/dev/null
echo; echo "Premi Invio per chiudere."; read
