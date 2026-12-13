#!/bin/bash
# setup-vibe.sh — Interactive greenfield setup for the vibe coding toolkit.
# 
# Usage: setup-vibe.sh [OPTIONS]
# Run with no flags for first-time interactive setup (recommended).
# Use flags on repeat runs to skip interactive prompts.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLKIT_DIR="${TOOLKIT_DIR:-$SCRIPT_DIR}"

# Parse flags
DRY_RUN=0
YES_APPLY=0
GLOBAL_MODELS=0
GLOBAL_COMMANDS=0
VERBOSE=0
RECENT=20
NO_ZDR_OK=""
PROJECT_ROOT=""
HELP=0

while [ $# -gt 0 ]; do
  case "$1" in
    -n|--dry-run)
      DRY_RUN=1
      ;;
    --yes-apply)
      YES_APPLY=1
      ;;
    --global-models)
      GLOBAL_MODELS=1
      ;;
    --local-models)
      GLOBAL_MODELS=0
      ;;
    --global-commands)
      GLOBAL_COMMANDS=1
      ;;
    --local-commands)
      GLOBAL_COMMANDS=0
      ;;
    --recent)
      shift
      RECENT="$1"
      ;;
    --no-zdr-ok)
      NO_ZDR_OK="--no-zdr-ok"
      ;;
    --project-root)
      shift
      PROJECT_ROOT="$1"
      ;;
    --toolkit-dir)
      shift
      TOOLKIT_DIR="$1"
      ;;
    -v|--verbose)
      VERBOSE=1
      ;;
    -h|--help)
      HELP=1
      ;;
    --version)
      python3 "$SCRIPT_DIR/toolkit_version.py"
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      exit 1
      ;;
  esac
  shift
done

if [ "$HELP" -eq 1 ]; then
  cat <<'USAGE'
Usage: setup-vibe.sh [OPTIONS]

Interactive setup for a new vibe coding toolkit project.

Options:
  -n, --dry-run            Show plan and exit; don't write anything
  --yes-apply              Skip confirmation and apply changes
  --global-models          Install models globally (default: local)
  --local-models           Install models locally (default)
  --global-commands        Install commands globally (default: local)
  --local-commands         Install commands locally (default)
  --recent N               Root-session sample size (default: 20)
  --no-zdr-ok              Include non-ZDR models
  --project-root PATH      Project root (default: git top-level or cwd)
  --toolkit-dir PATH       Toolkit location (default: script directory)
  --version                Show toolkit and OpenCode versions
  -v, --verbose            Stream sub-tool output
  -h, --help               Show this help
USAGE
  exit 0
fi

# --- Preconditions ---
if [ -z "$PROJECT_ROOT" ]; then
  PROJECT_ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
  if ! git rev-parse --show-toplevel >/dev/null 2>&1; then
    echo "⚠ Warning: not in a git repository. .gitignore won't take effect until 'git init'." >&2
  fi
fi

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 is required." >&2
  exit 1
fi

# Check required files
for file in recommend-models.py setup-model-choices.sh setup-global-model-choices.sh guard-project.py; do
  if [ ! -f "$TOOLKIT_DIR/$file" ]; then
    echo "Error: Missing required file: $TOOLKIT_DIR/$file" >&2
    exit 1
  fi
done

OPENCODE_MAJOR="$(python3 "$SCRIPT_DIR/toolkit_version.py" --major 2>/dev/null || true)"
if [ "$OPENCODE_MAJOR" = "2" ] && [ "$DRY_RUN" -eq 0 ]; then
  echo "Error: vibe-toolkit 1.x targets OpenCode v1, but OpenCode v2 was detected." >&2
  echo "Upgrade to vibe-toolkit 2.x to set up projects on OpenCode v2, or re-run with --dry-run to preview." >&2
  exit 1
fi

if [ "$GLOBAL_COMMANDS" -eq 1 ]; then
  if [ ! -f "$TOOLKIT_DIR/global-handoff-setup.sh" ]; then
    echo "Error: Missing required file for --global-commands: $TOOLKIT_DIR/global-handoff-setup.sh" >&2
    exit 1
  fi
fi

# --- Model Resolution ---
# Use test hook if set (for offline testing)
RECOMMEND_CMD="${VIBE_RECOMMEND_CMD:-$TOOLKIT_DIR/recommend-models.py}"

# Create temp candidate file for dry-run
CANDIDATE_TEMP="$(mktemp)"
trap 'rm -f "$CANDIDATE_TEMP"' EXIT

if [ "$VERBOSE" -eq 1 ]; then
  python3 "$RECOMMEND_CMD" --engine-select --output "$CANDIDATE_TEMP" --recent "$RECENT" $NO_ZDR_OK 2>&1 || {
    EXIT_CODE=$?
    if [ "$EXIT_CODE" -eq 3 ]; then
      echo "" >&2
      echo "⚠ Could not reach OpenRouter catalog; using built-in defaults." >&2
      python3 -c "import sys, json; sys.path.insert(0, '$TOOLKIT_DIR'); from opencode_config import MODEL_TIERS; d = {'complex': MODEL_TIERS['frontier'][0], 'routine': MODEL_TIERS['cheap'][0], 'explore': MODEL_TIERS['cheap'][0]}; print(json.dumps(d))" > "$CANDIDATE_TEMP"
    else
      exit "$EXIT_CODE"
    fi
  }
else
  python3 "$RECOMMEND_CMD" --engine-select --output "$CANDIDATE_TEMP" --recent "$RECENT" $NO_ZDR_OK 2>/dev/null || {
    EXIT_CODE=$?
    if [ "$EXIT_CODE" -eq 3 ]; then
      echo "⚠ Could not reach OpenRouter catalog; using built-in defaults." >&2
      python3 -c "import sys, json; sys.path.insert(0, '$TOOLKIT_DIR'); from opencode_config import MODEL_TIERS; d = {'complex': MODEL_TIERS['frontier'][0], 'routine': MODEL_TIERS['cheap'][0], 'explore': MODEL_TIERS['cheap'][0]}; print(json.dumps(d))" > "$CANDIDATE_TEMP"
    else
      exit "$EXIT_CODE"
    fi
  }
fi

# --- Build Dry-Run Plan ---
echo ""
echo "PLAN:"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Dry-run guard
echo ""
echo "1. Project guardrails (guard-project.py):"
if [ "$VERBOSE" -eq 1 ]; then
  python3 "$TOOLKIT_DIR/guard-project.py" --project-root "$PROJECT_ROOT" --config "$PROJECT_ROOT/opencode.jsonc" \
    $([ "$GLOBAL_COMMANDS" -eq 0 ] && echo "--install-commands" || echo "") --dry-run 2>&1 | sed 's/^/   /'
else
  python3 "$TOOLKIT_DIR/guard-project.py" --project-root "$PROJECT_ROOT" --config "$PROJECT_ROOT/opencode.jsonc" \
    $([ "$GLOBAL_COMMANDS" -eq 0 ] && echo "--install-commands" || echo "") --dry-run 2>/dev/null | sed 's/^/   /'
fi

# Dry-run model setup
echo ""
echo "2. Model choices (setup-model-choices.sh):"
if [ "$GLOBAL_MODELS" -eq 1 ]; then
  if [ "$VERBOSE" -eq 1 ]; then
    "$TOOLKIT_DIR/setup-model-choices.sh" --global --models-file "$CANDIDATE_TEMP" --dry-run 2>&1 | sed 's/^/   /'
  else
    "$TOOLKIT_DIR/setup-model-choices.sh" --global --models-file "$CANDIDATE_TEMP" --dry-run 2>/dev/null | sed 's/^/   /'
  fi
else
  if [ "$VERBOSE" -eq 1 ]; then
    "$TOOLKIT_DIR/setup-model-choices.sh" --local --project-root "$PROJECT_ROOT" --models-file "$CANDIDATE_TEMP" --dry-run 2>&1 | sed 's/^/   /'
  else
    "$TOOLKIT_DIR/setup-model-choices.sh" --local --project-root "$PROJECT_ROOT" --models-file "$CANDIDATE_TEMP" --dry-run 2>/dev/null | sed 's/^/   /'
  fi
fi

# Global commands dry-run
if [ "$GLOBAL_COMMANDS" -eq 1 ]; then
  echo ""
  echo "3. Global slash commands (global-handoff-setup.sh):"
  if [ "$VERBOSE" -eq 1 ]; then
    "$TOOLKIT_DIR/global-handoff-setup.sh" --dry-run 2>&1 | sed 's/^/   /'
  else
    "$TOOLKIT_DIR/global-handoff-setup.sh" --dry-run 2>/dev/null | sed 's/^/   /'
  fi
fi

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# If dry-run only, exit here
if [ "$DRY_RUN" -eq 1 ]; then
  exit 0
fi

# --- Confirm ---
if [ "$YES_APPLY" -eq 0 ]; then
  echo ""
  read -p "Apply these changes? [Y/n] " -n 1 -r
  echo
  if [[ $REPLY =~ ^[Nn]$ ]]; then
    exit 2
  fi
fi

# --- Apply ---
echo ""
echo "Applying changes..."

# 1. Copy candidate to project
cp "$CANDIDATE_TEMP" "$PROJECT_ROOT/candidate_models.json"

# 2. Apply guard
if [ "$VERBOSE" -eq 1 ]; then
  python3 "$TOOLKIT_DIR/guard-project.py" --project-root "$PROJECT_ROOT" --config "$PROJECT_ROOT/opencode.jsonc" \
    $([ "$GLOBAL_COMMANDS" -eq 0 ] && echo "--install-commands" || echo "") 2>&1
else
  python3 "$TOOLKIT_DIR/guard-project.py" --project-root "$PROJECT_ROOT" --config "$PROJECT_ROOT/opencode.jsonc" \
    $([ "$GLOBAL_COMMANDS" -eq 0 ] && echo "--install-commands" || echo "") >/dev/null
fi

# 3. Apply models
if [ "$GLOBAL_MODELS" -eq 1 ]; then
  if [ "$VERBOSE" -eq 1 ]; then
    "$TOOLKIT_DIR/setup-model-choices.sh" --global --models-file "$PROJECT_ROOT/candidate_models.json" 2>&1
  else
    "$TOOLKIT_DIR/setup-model-choices.sh" --global --models-file "$PROJECT_ROOT/candidate_models.json" >/dev/null
  fi
else
  if [ "$VERBOSE" -eq 1 ]; then
    "$TOOLKIT_DIR/setup-model-choices.sh" --local --project-root "$PROJECT_ROOT" --models-file "$PROJECT_ROOT/candidate_models.json" 2>&1
  else
    "$TOOLKIT_DIR/setup-model-choices.sh" --local --project-root "$PROJECT_ROOT" --models-file "$PROJECT_ROOT/candidate_models.json" >/dev/null
  fi
fi

# 4. Apply global commands if requested
if [ "$GLOBAL_COMMANDS" -eq 1 ]; then
  if [ "$VERBOSE" -eq 1 ]; then
    "$TOOLKIT_DIR/global-handoff-setup.sh" 2>&1
  else
    "$TOOLKIT_DIR/global-handoff-setup.sh" >/dev/null
  fi
fi

# --- Post-setup Validation ---
if command -v opencode >/dev/null 2>&1; then
  if (cd "$PROJECT_ROOT" && opencode debug config --pure >/dev/null 2>&1); then
    VALIDATION_STATUS="OK"
  else
    echo "Error: config validation failed." >&2
    exit 4
  fi
else
  VALIDATION_STATUS="skipped (opencode CLI not found)"
fi

# --- Success Summary ---
echo ""
echo "✓ Vibe setup complete: $(basename "$PROJECT_ROOT")"
COMPLEX=$(python3 -c "import json; print(json.load(open('$PROJECT_ROOT/candidate_models.json'))['complex'])" 2>/dev/null || echo "unknown")
ROUTINE=$(python3 -c "import json; print(json.load(open('$PROJECT_ROOT/candidate_models.json'))['routine'])" 2>/dev/null || echo "unknown")
EXPLORE=$(python3 -c "import json; print(json.load(open('$PROJECT_ROOT/candidate_models.json'))['explore'])" 2>/dev/null || echo "unknown")
echo "  Models ($([ "$GLOBAL_MODELS" -eq 1 ] && echo "global" || echo "local")): complex=$COMPLEX · routine=$ROUTINE · explore=$EXPLORE"
echo "  Guardrails: .scratch/ · opencode.jsonc · docs/agent-policy.md"
echo "  Commands ($([ "$GLOBAL_COMMANDS" -eq 1 ] && echo "global" || echo "local")): /handoff /resume /guard"
echo "  Config validated: $VALIDATION_STATUS"
echo ""
echo "Next:"
echo "  cd $PROJECT_ROOT && opencode      # press Tab to choose complex or routine"
echo "  Guide: $TOOLKIT_DIR/opencode_toolkit_getting_started_guide.md §4"
echo ""

exit 0
