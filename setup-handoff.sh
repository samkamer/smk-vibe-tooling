#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN=0
ADD_EXCLUDE=0
FORWARD=()

usage() {
  cat <<'EOF'
Usage: setup-handoff.sh [OPTIONS]

Install handoff/resume slash commands into ./.opencode/commands/.

Options:
  -n, --dry-run          Show planned changes without modifying files
  --exclude              Add .opencode/ and .handoff.md to .git/info/exclude
  --skip-customized      Preserve customized command files instead of updating
  --on-conflict MODE     backup (default), skip, or ask for customized files
  --version              Show toolkit and OpenCode versions
  -h, --help             Show this help message
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    -n|--dry-run)
      DRY_RUN=1
      FORWARD+=(--dry-run)
      ;;
    --exclude)
      ADD_EXCLUDE=1
      ;;
    --skip-customized)
      FORWARD+=(--skip-customized)
      ;;
    --on-conflict)
      [ "$#" -ge 2 ] || { echo "Error: --on-conflict requires a value." >&2; exit 1; }
      FORWARD+=(--on-conflict "$2")
      shift
      ;;
    --on-conflict=*)
      FORWARD+=(--on-conflict "${1#*=}")
      ;;
    --version)
      exec python3 "$SCRIPT_DIR/toolkit_version.py"
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
  shift
done

PROJECT_ROOT="$(pwd)"
export PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}"

if [ "$ADD_EXCLUDE" -eq 1 ]; then
  python3 -m vibe_toolkit.commands --local --project-root "$PROJECT_ROOT" --check-templates
  if ! EXCLUDE_FILE="$(git rev-parse --git-path info/exclude 2>/dev/null)"; then
    echo "Error: --exclude requested, but current directory is not a Git repository." >&2
    exit 1
  fi
fi

python3 -m vibe_toolkit.commands --local --project-root "$PROJECT_ROOT" --tag handoff ${FORWARD[@]+"${FORWARD[@]}"}

if [ "$DRY_RUN" -eq 1 ]; then
  if [ "$ADD_EXCLUDE" -eq 1 ]; then
    echo "[dry-run] Ensure .opencode/ and .handoff.md in $EXCLUDE_FILE"
  fi
  exit 0
fi

if [ "$ADD_EXCLUDE" -eq 1 ]; then
  mkdir -p "$(dirname "$EXCLUDE_FILE")"
  touch "$EXCLUDE_FILE"
  for pattern in '.opencode/' '.handoff.md'; do
    if ! grep -qxF "$pattern" "$EXCLUDE_FILE"; then
      printf '%s\n' "$pattern" >> "$EXCLUDE_FILE"
      echo "Added to $EXCLUDE_FILE: $pattern"
    fi
  done
fi

ls -la "$PROJECT_ROOT/.opencode/commands"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git status -s
fi
