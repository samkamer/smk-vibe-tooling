#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LEGACY="$SCRIPT_DIR/setup-global-model-choices.sh"

SCOPE="--local"          # default
PROJECT_ROOT=""
FORWARD=()

usage() {
  cat <<'EOF'
Usage: setup-model-choices.sh [OPTIONS]

Install or merge OpenCode model choices. Defaults to the project-local
<project-root>/opencode.jsonc. Use --global for ~/.config/opencode/opencode.jsonc.

Options:
  --local                  Target the project config (default)
  --global                 Target the global config
  --project-root <path>    Project root (default: git top-level or cwd)
  -n, --dry-run            Show planned changes without modifying files
  --overwrite              Overwrite model-owned keys, preserving other config keys
  --strict                 Fail if template values would override existing values
  --with-profile-defaults  Add compaction defaults and disable the build agent
  --models-file <path>     JSON with "complex", "routine", optional "explore"
  --version                Show toolkit and OpenCode versions
  -h, --help               Show this help

--config is not supported by this wrapper. Invoke the deprecated
setup-global-model-choices.sh directly if you need a custom target path.
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --local)
      SCOPE="--local"
      ;;
    --global)
      SCOPE="--global"
      ;;
    -n|--dry-run|--overwrite|--strict|--with-profile-defaults)
      FORWARD+=("$1")
      ;;
    --models-file|--project-root)
      [ "$#" -ge 2 ] || { echo "Error: $1 requires a value." >&2; exit 1; }
      FORWARD+=("$1" "$2")
      shift
      ;;
    --models-file=*|--project-root=*)
      FORWARD+=("${1%%=*}" "${1#*=}")
      ;;
    --config|--config=*)
      echo "Error: --config is not supported by setup-model-choices.sh; use --local/--global and --project-root." >&2
      exit 1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --version)
      exec python3 "$SCRIPT_DIR/toolkit_version.py"
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
  shift
done

[ -f "$LEGACY" ] || {
  echo "Error: missing required file: $LEGACY" >&2
  exit 1
}

export SETUP_MODEL_CHOICES_FROM_WRAPPER=1
# ${arr[@]+...} keeps empty-array expansion safe on bash 3.2 with `set -u`.
exec "$LEGACY" "$SCOPE" ${FORWARD[@]+"${FORWARD[@]}"}
