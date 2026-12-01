#!/bin/bash
# Doppio clic: riprende la campagna completa se alcuni job sono falliti o scaduti.
# I task gia' completati vengono riutilizzati; si rilanciano solo quelli mancanti e il merge.
cd "$(dirname "$0")"
bash scripts/leonardo/launch_from_mac.sh full resume
echo; echo "Premi Invio per chiudere."; read
