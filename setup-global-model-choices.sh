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

run_config_io() {
  PYTHONPATH="$TOOLKIT_DIR${PYTHONPATH:+:$PYTHONPATH}" python3 -m vibe_toolkit.config_io "$@"
}

detect_cli_version() {
    # Detect the OpenCode permission schema via `opencode --version`.
    # Returns "v2" or "v1".
    if ! command -v python3 >/dev/null 2>&1; then
        echo "v1"
        return
    fi
    local detected
    detected="$(run_config_io detect-format 2>/dev/null || true)"
    if [ "$detected" = "v2" ]; then
        echo "v2"
    else
        echo "v1"
    fi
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

# Determine config paths: use --config if provided, else apply scope logic
if [ -n "$CONFIG_PATH" ]; then
  # Resolve --config lexically without requiring its parent to exist yet.
  TARGET_FILE="$(python3 -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "$CONFIG_PATH")"
  CONFIG_DIR="$(dirname "$TARGET_FILE")"
elif [ "$SCOPE" = "local" ]; then
  # Local project scope
  if [ -n "$PROJECT_ROOT" ]; then
    requested_root="$PROJECT_ROOT"
    if ! PROJECT_ROOT="$(cd "$requested_root" 2>/dev/null && pwd)"; then
      echo "Error: --project-root '$requested_root' not found." >&2
      exit 1
    fi
  else
    PROJECT_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
  fi
  CONFIG_DIR="$PROJECT_ROOT"
  TARGET_FILE="$PROJECT_ROOT/opencode.jsonc"
else
  # Global scope (default if no scope or --global specified)
  if [ -n "${SNAP_REAL_HOME:-}" ]; then
    CONFIG_DIR="$SNAP_REAL_HOME/.config/opencode"
  elif [ -n "${XDG_CONFIG_HOME:-}" ]; then
    CONFIG_DIR="$XDG_CONFIG_HOME/opencode"
  else
    CONFIG_DIR="$HOME/.config/opencode"
  fi
  TARGET_FILE="$CONFIG_DIR/opencode.jsonc"
fi

# Keep local backups out of the project tree (scratch is disposable/gitignored).
if [ "$SCOPE" = "local" ] && [ -z "$CONFIG_PATH" ]; then
  BACKUP_DIR="$PROJECT_ROOT/.scratch/cache/model-choices-backups"
else
  BACKUP_DIR="$CONFIG_DIR/backups"
fi
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

TEMPLATE_FILE="$WORK_DIR/template.jsonc"
CANDIDATE_FILE="$WORK_DIR/candidate.jsonc"

# Validate --models-file early so we fail before touching anything
if [ -n "$MODELS_FILE" ]; then
  if [ ! -f "$MODELS_FILE" ]; then
    echo "Error: --models-file '$MODELS_FILE' not found." >&2
    exit 1
  fi
fi

# Detect CLI version and render the model-only template.
CLI_VERSION=$(detect_cli_version)

RENDER_ARGS=(render --format "$CLI_VERSION" --out "$TEMPLATE_FILE")
if [ "$PROFILE_DEFAULTS" -eq 1 ]; then
  RENDER_ARGS+=(--profile-defaults)
fi
if [ -n "$MODELS_FILE" ]; then
  RENDER_ARGS+=(--models-file "$MODELS_FILE")
fi
if ! PYTHONPATH="$TOOLKIT_DIR${PYTHONPATH:+:$PYTHONPATH}" python3 -m vibe_toolkit.models "${RENDER_ARGS[@]}"; then
  exit 1
fi

EXISTING_SOURCE=""
if [ -f "$TARGET_FILE" ]; then
  EXISTING_SOURCE="$TARGET_FILE"
elif [ -f "$CONFIG_DIR/opencode.json" ]; then
  EXISTING_SOURCE="$CONFIG_DIR/opencode.json"
fi

if [ "$OVERWRITE" -eq 0 ] && [ -n "$EXISTING_SOURCE" ]; then
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required to merge existing config ($EXISTING_SOURCE). Use --overwrite to replace." >&2
    exit 1
  fi
  MERGE_ARGS=("$EXISTING_SOURCE" "$TEMPLATE_FILE" "$CANDIDATE_FILE")
  if [ "$STRICT_MERGE" -eq 1 ]; then
    MERGE_ARGS+=(--strict)
  fi
  if ! run_config_io merge "${MERGE_ARGS[@]}"; then
    exit 1
  fi
  MODE_DESC="merge from $EXISTING_SOURCE"
else
  if [ "$OVERWRITE" -eq 1 ] && [ -n "$EXISTING_SOURCE" ]; then
    if ! run_config_io overlay "$EXISTING_SOURCE" "$TEMPLATE_FILE" "$CANDIDATE_FILE"; then
      exit 1
    fi
    MODE_DESC="overwrite"
  else
    cp "$TEMPLATE_FILE" "$CANDIDATE_FILE"
    if [ -n "$EXISTING_SOURCE" ]; then
      MODE_DESC="overwrite"
    else
      MODE_DESC="create"
    fi
  fi
fi

if command -v opencode >/dev/null 2>&1; then
  if ! val_detail="$(run_config_io validate "$CANDIDATE_FILE" 2>&1)"; then
    echo "Error: candidate OpenCode configuration failed schema validation; no files were modified." >&2
    [ -n "$val_detail" ] && echo "$val_detail" >&2
    exit 1
  fi
  echo "Verified: candidate OpenCode config schema is valid."
else
  echo "Warning: opencode CLI not found; skipped schema validation." >&2
fi

next_backup_path() {
  local base="$1"
  local candidate="$BACKUP_DIR/${base}.${TIMESTAMP}.bak"
  local n=1
  while [ -e "$candidate" ]; do
    candidate="$BACKUP_DIR/${base}.${TIMESTAMP}.${n}.bak"
    n=$((n + 1))
  done
  printf '%s\n' "$candidate"
}

BACKUP_FILES=()
add_backup_file() {
  local candidate="$1" existing
  [ -f "$candidate" ] || return 0
  for existing in "${BACKUP_FILES[@]+"${BACKUP_FILES[@]}"}"; do
    [ "$existing" = "$candidate" ] && return 0
  done
  BACKUP_FILES+=("$candidate")
}
add_backup_file "$TARGET_FILE"
add_backup_file "$CONFIG_DIR/opencode.jsonc"
add_backup_file "$CONFIG_DIR/opencode.json"

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[dry-run] Mode: $MODE_DESC"
  echo "[dry-run] Target file: $TARGET_FILE"
  for existing in "${BACKUP_FILES[@]+"${BACKUP_FILES[@]}"}"; do
    echo "[dry-run] Backup: $existing -> $(next_backup_path "$(basename "$existing")") (600)"
  done
  if [ -f "$TARGET_FILE" ]; then
    diff -u "$TARGET_FILE" "$CANDIDATE_FILE" || true
  else
    cat "$CANDIDATE_FILE"
  fi
  exit 0
fi

if [ ! -d "$CONFIG_DIR" ]; then
  mkdir -p "$CONFIG_DIR"
  chmod 755 "$CONFIG_DIR"
fi

for existing in "${BACKUP_FILES[@]+"${BACKUP_FILES[@]}"}"; do
  if [ ! -d "$BACKUP_DIR" ]; then
    mkdir -p "$BACKUP_DIR"
    chmod 700 "$BACKUP_DIR"
  fi
  backup_target="$(next_backup_path "$(basename "$existing")")"
  cp -p "$existing" "$backup_target"
  chmod 600 "$backup_target"
  echo "Backed up: $existing -> $backup_target (600)"
done

if [ -f "$TARGET_FILE" ]; then
  chmod --reference="$TARGET_FILE" "$CANDIDATE_FILE"
else
  chmod 644 "$CANDIDATE_FILE"
fi

mv "$CANDIDATE_FILE" "$TARGET_FILE"
echo "Installed ($MODE_DESC): $TARGET_FILE"
