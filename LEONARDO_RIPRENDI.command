#!/bin/bash
# Doppio clic: riprende l'ultima campagna se alcuni job sono falliti o scaduti.
# I task gia' completati vengono riutilizzati; si rilanciano solo quelli mancanti e il merge.
# Attenzione: usa il codice attuale del Mac solo per gli script di lancio, la campagna
# continua con la copia del codice salvata quando e' stata creata.
cd "$(dirname "$0")"
printf "Quale campagna riprendere? [full/test] (Invio = full): "; read mode; mode="${mode:-full}"
bash scripts/leonardo/launch_from_mac.sh "$mode" resume
echo; echo "Premi Invio per chiudere."; read
