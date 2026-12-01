#!/bin/bash
# Doppio clic: campagna completa su Leonardo (RQ1-RQ4 + fault windows, 10 ripetizioni).
# Copia il codice, sottomette i job e, a fine campagna, riporta risultati e grafici sul Mac.
cd "$(dirname "$0")"
echo "Lancio la campagna COMPLETA (centinaia di nodi DCGP per alcune ore)."
printf "Scrivi SI per confermare: "; read answer
[ "$answer" = SI ] || { echo "Annullato."; sleep 2; exit 0; }
bash scripts/leonardo/launch_from_mac.sh full new
echo; echo "Premi Invio per chiudere."; read
