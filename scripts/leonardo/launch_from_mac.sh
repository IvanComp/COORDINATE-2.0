#!/bin/bash
# Runs on the Mac (called by the LEONARDO_*.command files):
#   bash scripts/leonardo/launch_from_mac.sh test|full [new|resume]
# 1) checks the CINECA certificate, 2) copies the code to LEONARDO,
# 3) prepares the environment and submits the job arrays on the login node,
# 4) starts the Mac watcher that brings results and figures back when done.
cd "$(dirname "$0")/../.."
source scripts/leonardo/ssh_helper.sh
MODE="${1:?test|full}"; WHAT="${2:-new}"
echo "1/4  Controllo l'accesso a Leonardo..."
ensure_access || exit 1
state=$(lssh "bash $REMOTE_DIR/scripts/leonardo/status.sh $MODE --machine" 2>/dev/null)
if [ "$WHAT" = new ] && [ "${state%% *}" = running ]; then
  echo "C'e' gia' una campagna $MODE con job in coda: non ne lancio un'altra."
  echo "Per vederla: LEONARDO_STATO.command"
  exit 0
fi
echo "2/4  Copio il codice su Leonardo ($U@$HOST:$REMOTE_DIR)..."
push_code || { echo "Copia fallita."; exit 1; }
echo "3/4  Preparo l'ambiente e sottometto i job (sul nodo di login, in background)..."
lssh "cd $REMOTE_DIR && SBATCH_ACCOUNT=$SBATCH_ACCOUNT bash scripts/leonardo/remote_launch.sh $MODE $WHAT" \
  || { echo "Avvio fallito."; exit 1; }
echo "4/4  Avvio sul Mac l'attesa dei risultati..."
pkill -f "wait_and_fetch.sh $MODE" 2>/dev/null
nohup caffeinate -i bash scripts/leonardo/wait_and_fetch.sh "$MODE" > /dev/null 2>&1 < /dev/null &
echo
echo "Avviato. La preparazione (Python e RTLola) richiede qualche minuto, poi partono i job."
echo "Quando la campagna finisce, risultati e grafici arrivano da soli in results/leonardo-$MODE-<data>/"
echo "e ricevi una notifica. Il Mac deve restare acceso; se il certificato CINECA scade ti avvisa."
echo "Stato: doppio clic su LEONARDO_STATO.command"
