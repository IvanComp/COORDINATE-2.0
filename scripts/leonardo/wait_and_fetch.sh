#!/bin/bash
# Runs on the Mac in the background (started by LEONARDO_*.command). Every 10
# minutes checks the campaign on LEONARDO; when the merge job has finished it
# copies the results back, regenerates figures and tables and notifies.
#   bash scripts/leonardo/wait_and_fetch.sh test|full
cd "$(dirname "$0")/../.."
source scripts/leonardo/ssh_helper.sh
MODE="${1:-full}"
LOG="results/watcher-$MODE.log"; mkdir -p results
last_warn=0
for i in $(seq 1 1008); do  # up to 7 days, every 10 minutes
  state=$(lssh "bash $REMOTE_DIR/scripts/leonardo/status.sh $MODE --machine" 2>/dev/null)
  if [ -z "$state" ]; then
    now=$(date +%s)
    if [ $((now - last_warn)) -ge 3600 ]; then
      notify "Certificato CINECA scaduto: doppio clic su LEONARDO_STATO.command per rinnovarlo"
      last_warn=$now
    fi
    echo "$(date) no access (certificate?)" >> "$LOG"
  else
    set -- $state
    echo "$(date) phase=$1 queued=$2 done=$3/$4" >> "$LOG"
    case "$1" in
      merged)
        if bash scripts/leonardo/fetch_results.sh "$MODE" >> "$LOG" 2>&1; then
          notify "Campagna $MODE finita: risultati e grafici in $(cat results/latest-leonardo-$MODE.txt)"
          open "$(cat results/latest-leonardo-$MODE.txt)/figures" 2>/dev/null
          exit 0
        fi
        notify "Risultati copiati ma i grafici sono falliti: vedi $LOG"
        exit 1 ;;
      failed)
        bash scripts/leonardo/fetch_results.sh "$MODE" >> "$LOG" 2>&1
        notify "Campagna $MODE interrotta da errori: doppio clic su LEONARDO_STATO.command"
        exit 1 ;;
    esac
  fi
  sleep 600
done
notify "Dopo 7 giorni la campagna $MODE non e' finita: controlla con LEONARDO_STATO.command"
