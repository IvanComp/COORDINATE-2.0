#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/config.sh"
mkdir -p "$CAMPAIGN_ROOT"
if [[ -f "$CAMPAIGN_ROOT/prepared" ]]; then
    echo "Using prepared campaign at $CAMPAIGN_ROOT"
    exit 0
fi
if ! mkdir "$CAMPAIGN_ROOT/.prepare-lock"; then
    echo "Preparation is already running for $CAMPAIGN_ROOT" >&2
    exit 1
fi
trap 'rmdir "$CAMPAIGN_ROOT/.prepare-lock"' EXIT
cd "$REPO_DIR"
module purge
if [[ -n "${LEONARDO_PYTHON_MODULE:-}" ]]; then
    selected="$LEONARDO_PYTHON_MODULE"
    module load "$selected"
else
    selected=
    for candidate in python/3.12.3 python/3.11.7; do
        if module load "$candidate" 2>/dev/null; then selected="$candidate"; break; fi
    done
    [[ -n "$selected" ]] || { echo "Set LEONARDO_PYTHON_MODULE to an available Python module." >&2; exit 2; }
fi
python3 -c 'import sys; assert sys.version_info >= (3, 11), sys.version'
printf '%s\n' "$selected" > "$CAMPAIGN_ROOT/python.module"
mkdir -p "$CAMPAIGN_ROOT/source/Paper Results" "$CAMPAIGN_ROOT/logs"
cp -R sim scripts "$CAMPAIGN_ROOT/source/"
cp 'Paper Results/'*.py "$CAMPAIGN_ROOT/source/Paper Results/"
cp spec2.rtlola requirements.txt "$CAMPAIGN_ROOT/source/"
python3 -m venv "$CAMPAIGN_ROOT/venv"
load_campaign_python
python -m pip install 'numpy>=1.26' 'pandas>=2.0' 'scipy>=1.11' 'psutil>=5.9'
if [[ -n "${LEONARDO_RTLOLA_BINARY:-}" ]]; then
    install -m 755 "$LEONARDO_RTLOLA_BINARY" "$RTLOLA_BINARY_PATH"
else
    RTLOLA_TARGET_VENV="$CAMPAIGN_ROOT/venv" bash scripts/install_rtlola_venv.sh
fi
"$RTLOLA_BINARY_PATH" --version
python "$CAMPAIGN_ROOT/source/scripts/check_rtlola.py"
python -m pip freeze > "$CAMPAIGN_ROOT/python.freeze"
(
    cd "$CAMPAIGN_ROOT"
    find source -type f \( -name '*.py' -o -name '*.sh' -o -name '*.slurm' -o -name '*.rtlola' -o -name '*.json' -o -name 'requirements.txt' \) -print0 |
        sort -z | xargs -0 sha256sum
    sha256sum venv/bin/rtlola-cli python.freeze python.module
) > "$CAMPAIGN_ROOT/implementation.sha256"
revision="${COORDINATE_GIT_REVISION:-$(git rev-parse HEAD)}"
printf '%s\n' "$revision" > "$CAMPAIGN_ROOT/git_revision.txt"
printf '%s\n' "$MODE $RQ1_SHARDS $RQ3_SHARDS" > "$CAMPAIGN_ROOT/layout"
touch "$CAMPAIGN_ROOT/prepared"
echo "Prepared $CAMPAIGN_ROOT"
