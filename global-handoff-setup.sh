#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN=0
FORWARD=()

usage() {
  cat <<'EOF'
Usage: global-handoff-setup.sh [OPTIONS]

Install handoff/resume slash commands globally into ~/.config/opencode/commands/.

Options:
  -n, --dry-run          Show planned changes without modifying files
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

export PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}"
python3 -m vibe_toolkit.commands --global ${FORWARD[@]+"${FORWARD[@]}"}

if [ "$DRY_RUN" -eq 1 ]; then
  exit 0
fi

if [ -n "${SNAP_REAL_HOME:-}" ]; then
  CMD_DIR="$SNAP_REAL_HOME/.config/opencode/commands"
elif [ -n "${XDG_CONFIG_HOME:-}" ]; then
  CMD_DIR="$XDG_CONFIG_HOME/opencode/commands"
else
  CMD_DIR="$HOME/.config/opencode/commands"
fi
ls -la "$CMD_DIR"
