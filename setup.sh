#!/usr/bin/env bash
# Bootstrap AX-Odoo-Dev manifest-check scaffolding into a repo.
#
# Quick start (from inside a cloned repo):
#   curl -fsSL https://raw.githubusercontent.com/AX-Odoo-Dev/manifest-check-bootstrap/main/setup.sh | bash -s -- --series 20.0
#   wget -qO- https://raw.githubusercontent.com/AX-Odoo-Dev/manifest-check-bootstrap/main/setup.sh | bash -s -- --series 19.0
#
# Full flow (create branch, commit, push, open PR to dev):
#   curl -fsSL .../setup.sh | bash -s -- --series 20.0 --pr
#
set -euo pipefail

BASE_URL="${MANIFEST_CHECK_BASE_URL:-https://raw.githubusercontent.com/AX-Odoo-Dev/manifest-check-bootstrap/main}"
SERIES="${ODOO_SERIES:-20.0}"
DO_PR=0
DO_MERGE=0
BRANCH="chore-manifest-check"
TARGET=""

usage() {
  cat <<'EOF'
Usage: setup.sh [options] [REPO_DIR]

Options:
  -s, --series SERIES   Odoo series (e.g. 19.0, 20.0) [default: 20.0]
  -b, --base-url URL    Template base URL [default: GitHub raw of this repo]
      --branch NAME     Branch name for --pr [default: chore-manifest-check]
      --pr              Commit, push branch and open PR to dev (or main)
      --merge           With --pr, merge the PR once checks pass
  -h, --help            Show this help
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -s|--series)   SERIES="$2"; shift 2 ;;
    -b|--base-url) BASE_URL="${2%/}"; shift 2 ;;
    --branch)      BRANCH="$2"; shift 2 ;;
    --pr)          DO_PR=1; shift ;;
    --merge)       DO_MERGE=1; shift ;;
    -h|--help)     usage; exit 0 ;;
    *)             TARGET="$1"; shift ;;
  esac
done

TARGET="${TARGET:-$PWD}"
cd "$TARGET"

if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  echo "ERROR: $TARGET is not a git repository" >&2
  exit 1
fi

fetch_file() {
  local src="$1" dst="$2"
  mkdir -p "$(dirname "$dst")"
  curl -fsSL "$BASE_URL/$src" -o "$dst"
}

echo "==> Installing manifest-check scaffolding (Odoo $SERIES) in $TARGET"
fetch_file "templates/check_manifest.py" "scripts/check_manifest.py"
fetch_file "templates/manifest-check.yml" ".github/workflows/manifest-check.yml"
fetch_file "templates/manifest-check.json" ".manifest-check.json"

python3 - "$SERIES" <<'PY'
import json, pathlib, sys
p = pathlib.Path(".manifest-check.json")
cfg = json.loads(p.read_text(encoding="utf-8"))
cfg["odoo_series"] = sys.argv[1]
p.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
PY

touch .gitignore
for entry in ".DS_Store" "__pycache__/" "*.pyc"; do
  grep -qxF "$entry" .gitignore || printf '%s\n' "$entry" >> .gitignore
done

echo "==> Running manifest check"
python3 scripts/check_manifest.py --all

if [[ "$DO_PR" -eq 1 ]]; then
  echo "==> Preparing branch $BRANCH"
  git checkout -B "$BRANCH" 2>/dev/null || git checkout "$BRANCH"

  git config remote.origin.fetch "+refs/heads/*:refs/remotes/origin/*"
  git -c http.version=HTTP/1.1 fetch origin

  # Reconcile with current dev/main if the branch already exists remotely
  if git rev-parse --verify "origin/$BRANCH" >/dev/null 2>&1; then
    git merge --ff-only "origin/$BRANCH"
  fi

  git add -A
  if ! git diff --cached --quiet; then
    git commit -m "chore: add manifest check scaffolding"
  fi

  echo "==> Pushing $BRANCH"
  git -c http.version=HTTP/1.1 push origin "$BRANCH"

  BASE="dev"
  if ! git ls-remote --exit-code --heads origin dev >/dev/null 2>&1; then
    BASE="main"
  fi

  echo "==> Opening PR $BRANCH -> $BASE"
  if ! gh pr view "$BRANCH" --json url >/dev/null 2>&1; then
    gh pr create --base "$BASE" --head "$BRANCH" \
      --title "chore: add manifest check scaffolding" \
      --body "Bootstrap manifest-check workflow, script and configuration for Odoo $SERIES."
  fi

  if [[ "$DO_MERGE" -eq 1 ]]; then
    for _ in $(seq 1 12); do
      state=$(gh pr view "$BRANCH" --json mergeStateStatus,statusCheckRollup \
        --jq '.mergeStateStatus + "|" + ([.statusCheckRollup[].conclusion] | join(","))')
      if [[ "$state" == CLEAN\|* ]]; then
        gh pr merge "$BRANCH" --merge --delete-branch=false
        echo "==> PR merged into $BASE"
        break
      fi
      echo "    waiting for checks ($state)..."
      sleep 10
    done
  fi
fi

echo "==> Done"
