#!/usr/bin/env bash
set -euo pipefail

DRY_RUN=0
OVERWRITE=0
STRICT_MERGE=0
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
  --overwrite              Replace existing config instead of merging
  --strict                 Fail if template values would override different existing values
  --models-file <path>     JSON file with "complex" and "routine" model IDs to substitute
                           into the template (e.g. candidate_models.json from recommend-models.py).
                           Optional "explore" key overrides small_model and the explore sub-agent.
  --version                Show toolkit and OpenCode versions
  -h, --help               Show this help message
EOF
}

detect_cli_version() {
    # Detect if CLI supports V2 "permissions" or only V1 "permission"
    # Returns "v2" or "v1"
    if ! command -v opencode &>/dev/null; then
        echo "v1"
        return
    fi
    
    # Try to validate a V2 config probe in isolated environment
    local tmpdir=$(mktemp -d)
    local home_dir="$tmpdir/home"
    mkdir -p "$home_dir/.config/opencode"
    
    cat > "$home_dir/.config/opencode/opencode.jsonc" <<'PROBE'
{
  "$schema": "https://opencode.ai/config.json",
  "permissions": [
    {"action": "external_directory", "resource": "*", "effect": "ask"}
  ]
}
PROBE
    
    # Test with isolated HOME
    local output
    output=$(HOME="$home_dir" XDG_CONFIG_HOME="$home_dir/.config" opencode debug config --pure 2>&1 || true)
    rm -rf "$tmpdir"
    
    # Check if error message mentions V2 not being supported
    if echo "$output" | grep -q "V2 permissions are not supported"; then
        echo "v1"
    elif [ -z "$output" ] || ! echo "$output" | grep -q "Error"; then
        # No error or empty output = V2 is supported
        echo "v2"
    else
        # Some other error; default to v1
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

# Determine config paths: use --config if provided, else apply scope logic
if [ -n "$CONFIG_PATH" ]; then
  # Legacy --config path, existing behavior
  TARGET_FILE="$(cd "$(dirname "$CONFIG_PATH")" && pwd)/$(basename "$CONFIG_PATH")"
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
  CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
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
PATCHED_TEMPLATE="$WORK_DIR/patched_template.jsonc"

# Validate --models-file early so we fail before touching anything
if [ -n "$MODELS_FILE" ]; then
  if [ ! -f "$MODELS_FILE" ]; then
    echo "Error: --models-file '$MODELS_FILE' not found." >&2
    exit 1
  fi
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 is required to apply --models-file." >&2
    exit 1
  fi
fi

# Detect CLI version and emit appropriate template
CLI_VERSION=$(detect_cli_version)

if [ "$CLI_VERSION" = "v2" ]; then
    # V2 template with "permissions" array
    cat <<'EOF' > "$TEMPLATE_FILE"
{
  "$schema": "https://opencode.ai/config.json",
  "model": "openrouter/anthropic/claude-sonnet-4.6",
  "small_model": "openrouter/deepseek/deepseek-v4.1-flash-1017",
  "agent": {
    "complex": {
      "mode": "primary",
      "description": "Frontier model for multi-file refactors, architecture, and complex debugging",
      "model": "openrouter/anthropic/claude-sonnet-4.6",
      "color": "warning"
    },
    "routine": {
      "mode": "primary",
      "description": "Fast, low-cost model for single-file edits, tests, and routine tasks",
      "model": "openrouter/deepseek/deepseek-v4.1-flash-1017",
      "color": "success"
    },
    "explore": {
      "mode": "subagent",
      "model": "openrouter/deepseek/deepseek-v4.1-flash-1017"
    },
    "build": {
      "disable": true
    }
  },
  "permissions": [
    {"action": "external_directory", "resource": "*", "effect": "deny"},
    {"action": "external_directory", "resource": "__TOOLKIT_DIR__/*", "effect": "allow"},
    {"action": "external_directory", "resource": "$HOME/.local/share/opencode/opencode.db*", "effect": "allow"},
    {"action": "read", "resource": "$HOME/.ssh/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.aws/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.gnupg/*", "effect": "deny"},
    {"action": "shell", "resource": "sudo", "effect": "deny"},
    {"action": "shell", "resource": "sudo *", "effect": "deny"},
    {"action": "shell", "resource": "sudo -*", "effect": "deny"},
    {"action": "shell", "resource": "sudo -* *", "effect": "deny"},
    {"action": "shell", "resource": "env sudo *", "effect": "deny"},
    {"action": "shell", "resource": "command sudo *", "effect": "deny"},
    {"action": "shell", "resource": "/usr/bin/sudo *", "effect": "deny"},
    {"action": "shell", "resource": "/bin/sudo *", "effect": "deny"},
    {"action": "subagent", "resource": "*", "effect": "ask"},
    {"action": "subagent", "resource": "explore", "effect": "allow"},
    {"action": "subagent", "resource": "general", "effect": "deny"}
  ],
  "compaction": {
    "auto": true,
    "keep": { "tokens": 15000 },
    "buffer": "20%"
  }
}
EOF
else
    # V1 template with "permission" object
    cat <<'EOF' > "$TEMPLATE_FILE"
{
  "$schema": "https://opencode.ai/config.json",
  "model": "openrouter/anthropic/claude-sonnet-4.6",
  "small_model": "openrouter/deepseek/deepseek-v4.1-flash-1017",
  "agent": {
    "complex": {
      "mode": "primary",
      "description": "Frontier model for multi-file refactors, architecture, and complex debugging",
      "model": "openrouter/anthropic/claude-sonnet-4.6",
      "color": "warning",
      "permission": {
        "edit": "allow",
        "bash": "allow",
        "task": {
          "*": "deny",
          "explore": "allow"
        }
      }
    },
    "routine": {
      "mode": "primary",
      "description": "Fast, low-cost model for single-file edits, tests, and routine tasks",
      "model": "openrouter/deepseek/deepseek-v4.1-flash-1017",
      "color": "success",
      "permission": {
        "edit": "allow",
        "bash": "allow",
        "task": {
          "*": "deny",
          "explore": "allow"
        }
      }
    },
    "explore": {
      "mode": "subagent",
      "model": "openrouter/deepseek/deepseek-v4.1-flash-1017",
      "permission": {
        "bash": {
          "*": "deny"
        }
      }
    },
    "build": {
      "disable": true
    }
  },
  "permission": {
    "external_directory": "ask",
    "read": {
      "$HOME/.ssh/*": "deny",
      "$HOME/.aws/*": "deny",
      "$HOME/.gnupg/*": "deny",
      "$HOME/.config/*": "ask"
    },
    "bash": {
      "sudo": "deny",
      "sudo *": "deny",
      "sudo -*": "deny",
      "sudo -* *": "deny",
      "env sudo *": "deny",
      "command sudo *": "deny",
      "/usr/bin/sudo *": "deny",
      "/bin/sudo *": "deny"
    },
    "task": {
      "*": "ask",
      "explore": "allow",
      "general": "deny"
    }
  },
  "compaction": {
    "auto": true,
    "keep": { "tokens": 15000 },
    "buffer": "20%"
  }
}
EOF
fi

# Inject the toolkit path into the V2 allow rule (heredoc is single-quoted).
if [ "$CLI_VERSION" = "v2" ]; then
  escaped_toolkit=$(printf '%s' "$TOOLKIT_DIR" | sed 's/[&|\\]/\\&/g')
  sed -i "s|__TOOLKIT_DIR__|$escaped_toolkit|g" "$TEMPLATE_FILE"
fi

# Apply --models-file substitutions to the template before merging
if [ -n "$MODELS_FILE" ]; then
  python3 - "$TEMPLATE_FILE" "$MODELS_FILE" "$PATCHED_TEMPLATE" <<'PYEOF'
import json
import sys
from pathlib import Path

template_path = Path(sys.argv[1])
models_path = Path(sys.argv[2])
out_path = Path(sys.argv[3])

try:
    models = json.loads(models_path.read_text(encoding="utf-8"))
except (OSError, json.JSONDecodeError) as exc:
    print(f"Error reading --models-file: {exc}", file=sys.stderr)
    sys.exit(1)

complex_id = models.get("complex", "").strip()
routine_id = models.get("routine", "").strip()
explore_id = models.get("explore", "").strip() or routine_id

if not complex_id or not routine_id:
    print("Error: --models-file must contain non-empty 'complex' and 'routine' keys.", file=sys.stderr)
    sys.exit(1)

complex_or = f"openrouter/{complex_id}"
routine_or = f"openrouter/{routine_id}"
explore_or = f"openrouter/{explore_id}"

cfg = json.loads(template_path.read_text(encoding="utf-8"))
cfg["model"] = complex_or
cfg["small_model"] = explore_or
cfg.setdefault("agent", {})
cfg["agent"].setdefault("complex", {})["model"] = complex_or
cfg["agent"].setdefault("routine", {})["model"] = routine_or
cfg["agent"].setdefault("explore", {})["model"] = explore_or

out_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
print(f"Models applied: complex={complex_or}  routine={routine_or}  explore={explore_or}")
PYEOF
  TEMPLATE_FILE="$PATCHED_TEMPLATE"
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
  python3 - "$EXISTING_SOURCE" "$TEMPLATE_FILE" "$CANDIDATE_FILE" "$STRICT_MERGE" <<'PYEOF'
import json
import re
import sys
from pathlib import Path

def strip_jsonc(text: str) -> str:
    pattern = re.compile(r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*[\s\S]*?\*/', re.MULTILINE)
    no_comments = pattern.sub(lambda m: m.group(1) if m.group(1) else "", text)
    return re.sub(r",(\s*[}\]])", r"\1", no_comments)

def deep_merge(base, overlay, path="$"):
    conflicts = []
    overrides = []

    def merge(base_value, overlay_value, path):
        if isinstance(base_value, dict) and isinstance(overlay_value, dict):
            merged = dict(base_value)
            for key, value in overlay_value.items():
                child_path = f"{path}.{key}" if path != "$" else f"$.{key}"
                if key in merged:
                    merged[key] = merge(merged[key], value, child_path)[0]
                else:
                    merged[key] = value
            return merged, conflicts, overrides

        if isinstance(base_value, list) and isinstance(overlay_value, list):
            if base_value != overlay_value:
                overrides.append(path)
            return overlay_value, conflicts, overrides

        if isinstance(base_value, dict) != isinstance(overlay_value, dict) or (
            isinstance(base_value, list) != isinstance(overlay_value, list)
        ):
            conflicts.append(path)
            return base_value, conflicts, overrides

        if base_value != overlay_value:
            overrides.append(path)
        return overlay_value, conflicts, overrides

    merged, conflicts, overrides = merge(base, overlay, path)
    return merged, conflicts, overrides

existing_path = Path(sys.argv[1])
template_path = Path(sys.argv[2])
out_path = Path(sys.argv[3])
strict_merge = sys.argv[4] == "1"

try:
    base_cfg = json.loads(strip_jsonc(existing_path.read_text(encoding="utf-8")))
except Exception as exc:
    print(f"Error parsing existing config {existing_path}: {exc}", file=sys.stderr)
    sys.exit(1)

if not isinstance(base_cfg, dict):
    print(f"Error: existing config {existing_path} root must be a JSON object.", file=sys.stderr)
    sys.exit(1)

overlay_cfg = json.loads(strip_jsonc(template_path.read_text(encoding="utf-8")))
merged_cfg, conflicts, overrides = deep_merge(base_cfg, overlay_cfg)
if conflicts:
    print("Error: cannot merge incompatible values at: " + ", ".join(conflicts), file=sys.stderr)
    sys.exit(1)
if strict_merge and overrides:
    print("Error: template differs from existing values at: " + ", ".join(overrides), file=sys.stderr)
    sys.exit(1)
if overrides:
    print("Template will override existing values at: " + ", ".join(overrides))
out_path.write_text(json.dumps(merged_cfg, indent=2) + "\n", encoding="utf-8")
PYEOF
  MODE_DESC="merge from $EXISTING_SOURCE"
else
  cp "$TEMPLATE_FILE" "$CANDIDATE_FILE"
  if [ -n "$EXISTING_SOURCE" ]; then
    MODE_DESC="overwrite"
  else
    MODE_DESC="create"
  fi
fi

if command -v opencode >/dev/null 2>&1; then
  VAL_HOME="$WORK_DIR/val-home"
  VAL_PROJECT="$WORK_DIR/val-project"
  mkdir -p "$VAL_HOME/.config/opencode" "$VAL_PROJECT"
  cp "$CANDIDATE_FILE" "$VAL_HOME/.config/opencode/opencode.jsonc"
  # Run from an empty project dir so a cwd opencode.jsonc cannot leak into validation.
  if ! ( cd "$VAL_PROJECT" && HOME="$VAL_HOME" XDG_CONFIG_HOME="$VAL_HOME/.config" XDG_DATA_HOME="$VAL_HOME/.local/share" XDG_CACHE_HOME="$VAL_HOME/.cache" XDG_STATE_HOME="$VAL_HOME/.local/state" opencode debug config --pure >/dev/null ); then
    echo "Error: candidate OpenCode configuration failed schema validation; no files were modified." >&2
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

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[dry-run] Mode: $MODE_DESC"
  echo "[dry-run] Target file: $TARGET_FILE"
  for existing in "$CONFIG_DIR/opencode.jsonc" "$CONFIG_DIR/opencode.json"; do
    if [ -f "$existing" ]; then
      echo "[dry-run] Backup: $existing -> $(next_backup_path "$(basename "$existing")") (600)"
    fi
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

for existing in "$CONFIG_DIR/opencode.jsonc" "$CONFIG_DIR/opencode.json"; do
  if [ -f "$existing" ]; then
    if [ ! -d "$BACKUP_DIR" ]; then
      mkdir -p "$BACKUP_DIR"
      chmod 700 "$BACKUP_DIR"
    fi
    backup_target="$(next_backup_path "$(basename "$existing")")"
    cp -p "$existing" "$backup_target"
    chmod 600 "$backup_target"
    echo "Backed up: $existing -> $backup_target (600)"
  fi
done

if [ -f "$TARGET_FILE" ]; then
  chmod --reference="$TARGET_FILE" "$CANDIDATE_FILE"
else
  chmod 644 "$CANDIDATE_FILE"
fi

mv "$CANDIDATE_FILE" "$TARGET_FILE"
echo "Installed ($MODE_DESC): $TARGET_FILE"
