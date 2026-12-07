#!/usr/bin/env bash
set -euo pipefail

CONFIG_DIR="$HOME/.config/opencode"
BACKUP_DIR="$CONFIG_DIR/backups"
TARGET_FILE="$CONFIG_DIR/opencode.jsonc"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"

mkdir -p "$CONFIG_DIR"
chmod 755 "$CONFIG_DIR"

for existing in "$CONFIG_DIR/opencode.jsonc" "$CONFIG_DIR/opencode.json"; do
  if [ -f "$existing" ]; then
    mkdir -p "$BACKUP_DIR"
    chmod 755 "$BACKUP_DIR"
    base_name="$(basename "$existing")"
    cp -p "$existing" "$BACKUP_DIR/${base_name}.${TIMESTAMP}.bak"
    echo "Backed up: $existing -> $BACKUP_DIR/${base_name}.${TIMESTAMP}.bak"
  fi
done

cat <<'EOF' > "$TARGET_FILE"
{
  "$schema": "https://opencode.ai/config.json",
  // Default model when OpenCode launches
  "model": "openrouter/anthropic/claude-sonnet-4.6",
  // Background session titles & compaction summaries
  "small_model": "openrouter/qwen/qwen3.5-flash-02-23",

  "agent": {
    // Primary agent 1: Deep architectural work, multi-file refactors, tricky debugging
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

    // Primary agent 2: Straightforward edits, CLI scripts, unit tests, deterministic fixes
    "routine": {
      "mode": "primary",
      "description": "Fast, low-cost model for single-file edits, tests, and routine tasks",
      "model": "openrouter/qwen/qwen3.5-flash-02-23",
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

    // Read-only codebase search subagent pinned to the ultra-cheap model
    "explore": {
      "mode": "subagent",
      "model": "openrouter/qwen/qwen3.5-flash-02-23"
    },

    // Disable built-in 'build' so Tab cycles cleanly through complex -> routine -> plan
    "build": {
      "disable": true
    }
  },

  "permission": {
    "external_directory": "deny",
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

chmod 644 "$TARGET_FILE"
echo "Installed: $TARGET_FILE (644)"
opencode debug config >/dev/null && echo "Verified: OpenCode config schema is valid."