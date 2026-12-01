#!/bin/bash
# Doppio clic: rigenera figure e tabelle di RQ1-RQ4 dall'ultima campagna completa riportata
# da Leonardo (oppure, se non c'e', dai risultati in "Paper Results").
cd "$(dirname "$0")"
if [ -s results/latest-leonardo-full.txt ]; then src="$(cat results/latest-leonardo-full.txt)/merged"; out="$(dirname "$src")/figures"
else src="Paper Results"; out="Paper Results/paper_figures_latest"; fi
echo "Dati:   $src"; echo "Output: $out"; echo
bash scripts/make_figures.sh "$src" "$out" && open "$out"
echo; echo "Premi Invio per chiudere."; read
