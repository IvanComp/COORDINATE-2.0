# Sourced by the LEONARDO_*.command files on the Mac (same approach as
# AgenticTimeRobustness). Every remote call has a hard time limit, so a stuck
# LEONARDO login node can never freeze the window.
# Override any value by exporting it before launching a .command file.
U="${LEONARDO_USER:-icompagn}"
HOST="${LEONARDO_HOST:-login.leonardo.cineca.it}"
STEP_ACCOUNT="${STEP_ACCOUNT:-ivan.compagnucci@gssi.it}"
SBATCH_ACCOUNT="${SBATCH_ACCOUNT:-inf26_enesma_0}"
REMOTE_DIR="${REMOTE_DIR:-COORDINATE-2.0}"
SSHOPTS=(-o BatchMode=yes -o ConnectTimeout=15 -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -o LogLevel=ERROR)
limit() { local s=$1; shift; perl -e 'alarm shift; exec @ARGV' "$s" "$@"; }   # macOS has no `timeout`
lssh() { limit "${LSSH_LIMIT:-60}" ssh "${SSHOPTS[@]}" "$U@$HOST" "$@"; }
notify() { osascript -e "display notification \"$1\" with title \"COORDINATE su Leonardo\" sound name \"Glass\"" 2>/dev/null; }
ensure_access() {
  local attempt out
  for attempt in 1 2 3 4 5 6; do
    out=$(LSSH_LIMIT=30 lssh hostname 2>&1) && { echo "     Connesso a $out"; return 0; }
    if echo "$out" | grep -q "Permission denied"; then
      echo "     Serve il certificato CINECA: si apre il browser per il login."
      step ssh login "$STEP_ACCOUNT" --provisioner cineca-hpc || return 1
    else
      echo "     Leonardo non risponde (tentativo $attempt di 6), riprovo..."
      sleep 10
    fi
  done
  echo "Il login di Leonardo non risponde in questo momento. Riprova fra qualche minuto."
  return 1
}
# Copies the code needed by the campaign (no results, no UI, no git history)
# and records the local git revision, marking uncommitted changes.
push_code() {
  local revision
  revision="$(git rev-parse HEAD 2>/dev/null || echo unknown)"
  if [ -n "$(git status --porcelain --untracked-files=no 2>/dev/null)" ]; then
    revision="$revision-dirty-$(git diff HEAD | shasum -a 256 | cut -c1-12)"
  fi
  printf '%s\n' "$revision" > source_revision.txt
  limit 600 rsync -a --delete -e "ssh ${SSHOPTS[*]}" \
    --exclude .git --exclude .venv --exclude venv --exclude results --exclude ui --exclude img \
    --exclude node_modules --exclude __pycache__ --exclude .DS_Store --exclude rtlola-cli \
    --exclude 'Paper Results/RQ*/' --exclude 'Paper Results/paper_figures*' --exclude 'Paper Results/stats/' \
    --exclude '*.ipynb' --exclude logs --exclude campaigns \
    ./ "$U@$HOST:$REMOTE_DIR/"
  local status=$?
  rm -f source_revision.txt
  return $status
}
