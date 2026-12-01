#!/bin/bash
# Runs on the Mac: regenerates the figures and tables of RQ1-RQ4.
#   bash scripts/make_figures.sh <results folder> [output folder]
# Creates .venv with the plotting dependencies the first time.
set -euo pipefail
cd "$(dirname "$0")/.."
RESULTS="${1:?results folder, e.g. results/leonardo-full-<date>/merged}"
OUT="${2:-$(dirname "$RESULTS")/figures}"
if ! .venv/bin/python -c "import numpy, pandas, matplotlib, scipy, psutil" 2>/dev/null; then
  echo "Preparo l'ambiente Python (.venv), solo la prima volta..."
  python3 -m venv .venv
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q 'numpy>=1.26' 'pandas>=2.0' 'matplotlib>=3.8' 'scipy>=1.11' 'psutil>=5.9'
fi
MPLBACKEND=Agg .venv/bin/python "Paper Results/make_paper_figures.py" "$RESULTS" --out "$OUT"
