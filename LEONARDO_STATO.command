#!/bin/bash
# Doppio clic: stato della campagna completa su Leonardo (job, task completati, errori).
# Se serve, rinnova il certificato CINECA, riavvia l'attesa sul Mac (es. dopo un riavvio)
# e, se la campagna e' finita ma i risultati non sono ancora sul Mac, li riporta e fa i grafici.
cd "$(dirname "$0")"
source scripts/leonardo/ssh_helper.sh
ensure_access || { echo "Premi Invio per chiudere."; read; exit 1; }
mode=full
echo; echo "================ Campagna $mode"
LSSH_LIMIT=90 lssh "bash $REMOTE_DIR/scripts/leonardo/status.sh $mode"
state=$(lssh "bash $REMOTE_DIR/scripts/leonardo/status.sh $mode --machine" 2>/dev/null)
phase="${state%% *}"; root="${state##* }"
local_dir="results/leonardo-$(basename "$root" | sed 's/^coordinate-//')"
echo; echo "== Attesa sul Mac:"
if pgrep -f "wait_and_fetch.sh $mode" > /dev/null; then
  echo "attiva"
elif [ "$phase" = running ] || [ "$phase" = preparing ]; then
  nohup caffeinate -i bash scripts/leonardo/wait_and_fetch.sh "$mode" > /dev/null 2>&1 < /dev/null &
  echo "non era attiva: riavviata"
else
  echo "non attiva (nessuna campagna in corso)"
fi
if [ "$phase" = merged ] && [ ! -d "$local_dir/figures" ]; then
  echo; echo "== La campagna e' finita ma i risultati non sono sul Mac: li riporto e faccio i grafici..."
  bash scripts/leonardo/fetch_results.sh "$mode" && open "$local_dir/figures" 2>/dev/null
fi
tail -n 3 "results/watcher-$mode.log" 2>/dev/null
echo; echo "Premi Invio per chiudere."; read
