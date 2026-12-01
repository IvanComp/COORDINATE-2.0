#!/bin/bash
# Doppio clic: prova veloce su Leonardo (2 ripetizioni da 1 giorno simulato, poche condizioni).
# Copia il codice, sottomette i job e, a fine prova, riporta risultati e grafici sul Mac.
cd "$(dirname "$0")"
bash scripts/leonardo/launch_from_mac.sh test new
echo; echo "Premi Invio per chiudere."; read
