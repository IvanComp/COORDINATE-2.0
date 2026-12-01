#!/bin/bash
# Doppio clic: riavvia sul Mac l'attesa che riporta risultati e grafici quando la campagna finisce
# (serve dopo un riavvio del Mac o se l'attesa si e' fermata).
cd "$(dirname "$0")"
printf "Quale campagna? [full/test] (Invio = full): "; read mode; mode="${mode:-full}"
pkill -f "wait_and_fetch.sh $mode" 2>/dev/null
nohup caffeinate -i bash scripts/leonardo/wait_and_fetch.sh "$mode" > /dev/null 2>&1 < /dev/null &
echo "Attesa riavviata. Quando la campagna finisce ricevi una notifica. Puoi chiudere questa finestra."
sleep 3
