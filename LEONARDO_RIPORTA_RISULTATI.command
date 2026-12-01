#!/bin/bash
# Doppio clic: riporta sul Mac risultati e log dell'ultima campagna e rigenera i grafici.
# Di norma non serve: l'attesa automatica lo fa da sola quando la campagna finisce.
cd "$(dirname "$0")"
source scripts/leonardo/ssh_helper.sh
ensure_access || { echo "Premi Invio per chiudere."; read; exit 1; }
printf "Quale campagna? [full/test] (Invio = full): "; read mode; mode="${mode:-full}"
bash scripts/leonardo/fetch_results.sh "$mode" && open "$(cat results/latest-leonardo-$mode.txt)/figures" 2>/dev/null
echo; echo "Premi Invio per chiudere."; read
