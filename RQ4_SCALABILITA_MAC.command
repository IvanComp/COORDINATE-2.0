#!/bin/bash
# Doppio clic: esegue sul Mac lo sweep di scalabilita' RQ4 (profilo hardware "Commodity"),
# lo stesso che gira su Leonardo: CE e DA, 22 configurazioni x 10 ripetizioni, una simulazione
# alla volta per misurare il wall time senza interferenze. Richiede molte ore: lascia il Mac
# acceso e collegato alla corrente, senza altri lavori pesanti. Si puo' interrompere e
# rilanciare: le simulazioni gia' fatte vengono riutilizzate.
cd "$(dirname "$0")"
if ! .venv/bin/python -c "import numpy, pandas, psutil" 2>/dev/null; then
  python3 -m venv .venv && .venv/bin/python -m pip install -q 'numpy>=1.26' 'pandas>=2.0' 'matplotlib>=3.8' 'scipy>=1.11' 'psutil>=5.9'
fi
mkdir -p "Paper Results/RQ4"
LOG="Paper Results/RQ4/rq4_mac_sweep.log"
echo "Avvio lo sweep RQ4 sul Mac. Log: $LOG"
caffeinate -i .venv/bin/python -u "Paper Results/run_rq4_experiments.py" \
  --extended-sweep --coord-labels CE,DA --machine-label mac --repetitions 10 --workers 1 2>&1 | tee -a "$LOG"
osascript -e 'display notification "Sweep RQ4 sul Mac terminato" with title "COORDINATE" sound name "Glass"' 2>/dev/null
echo; echo "Premi Invio per chiudere."; read
