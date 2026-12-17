#!/usr/bin/env bash
set -euo pipefail

DRY_RUN=0
OVERWRITE=0
STRICT_MERGE=0
PROFILE_DEFAULTS=0
MODELS_FILE=""
CONFIG_PATH=""
SCOPE=""
PROJECT_ROOT=""
TOOLKIT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
DEPRECATED:
  setup-global-model-choices.sh is deprecated and will be removed in a future
  release. Use setup-model-choices.sh instead (defaults to local project scope).

Usage: setup-global-model-choices.sh [OPTIONS]

Install or merge OpenCode model choices into a configuration file.
Default target: ~/.config/opencode/opencode.jsonc (global).
With --config, target a project-local or custom path.

Options:
  --local                  Target project-local opencode.jsonc (default: <project-root>/opencode.jsonc)
  --global                 Target global config (default: ~/.config/opencode/opencode.jsonc)
  --project-root <path>    Project root directory (default: git top-level or cwd)
  -n, --dry-run            Validate and show planned changes without modifying files
  --config <path>          Target configuration file (deprecated; use --local/--global instead).
                           If provided, overrides --local/--global.
  --overwrite              Overwrite model-owned keys, preserving other config keys
  --strict                 Fail if template values would override different existing values
  --with-profile-defaults  Add compaction defaults and disable the build agent
  --models-file <path>     JSON file with "complex" and "routine" model IDs to substitute
                           into the template (e.g. candidate_models.json from recommend-models.py).
                           Optional "explore" key overrides small_model and the explore sub-agent.
  --version                Show toolkit and OpenCode versions
  -h, --help               Show this help message
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    -n|--dry-run)
      DRY_RUN=1
      ;;
    --overwrite)
      OVERWRITE=1
      ;;
    --strict)
      STRICT_MERGE=1
      ;;
    --with-profile-defaults)
      PROFILE_DEFAULTS=1
      ;;
    --local)
      SCOPE="local"
      ;;
    --global)
      SCOPE="global"
      ;;
    --project-root|--config|--models-file)
      if [ "$#" -lt 2 ]; then
        echo "Error: $1 requires a value." >&2
        usage >&2
        exit 1
      fi
      case "$1" in
        --project-root) PROJECT_ROOT="$2" ;;
        --config) CONFIG_PATH="$2" ;;
        --models-file) MODELS_FILE="$2" ;;
      esac
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --version)
      python3 "$TOOLKIT_DIR/toolkit_version.py"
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

# Emit deprecation warning unless called from wrapper
if [ "${SETUP_MODEL_CHOICES_FROM_WRAPPER:-0}" != "1" ]; then
  echo "Warning: setup-global-model-choices.sh is deprecated; use setup-model-choices.sh instead." >&2
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 is required." >&2
  exit 1
fi

if [ -n "$MODELS_FILE" ] && [ ! -f "$MODELS_FILE" ]; then
  echo "Error: --models-file '$MODELS_FILE' not found." >&2
  exit 1
fi

PY_ARGS=(setup)
if [ -n "$CONFIG_PATH" ]; then
  PY_ARGS+=(--config "$CONFIG_PATH")
elif [ "$SCOPE" = "local" ]; then
  if [ -n "$PROJECT_ROOT" ]; then
    requested_root="$PROJECT_ROOT"
    if ! PROJECT_ROOT="$(cd "$requested_root" 2>/dev/null && pwd)"; then
      echo "Error: --project-root '$requested_root' not found." >&2
      exit 1
    fi
  else
    PROJECT_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
  fi
  PY_ARGS+=(--scope local --project-root "$PROJECT_ROOT")
else
  PY_ARGS+=(--scope global)
fi

if [ "$DRY_RUN" -eq 1 ]; then
  PY_ARGS+=(--dry-run)
fi
if [ "$OVERWRITE" -eq 1 ]; then
  PY_ARGS+=(--overwrite)
fi
if [ "$STRICT_MERGE" -eq 1 ]; then
  PY_ARGS+=(--strict)
fi
if [ "$PROFILE_DEFAULTS" -eq 1 ]; then
  PY_ARGS+=(--profile-defaults)
fi
if [ -n "$MODELS_FILE" ]; then
  PY_ARGS+=(--models-file "$MODELS_FILE")
fi

export PYTHONPATH="$TOOLKIT_DIR${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m vibe_toolkit.models "${PY_ARGS[@]}"
