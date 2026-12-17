#!/usr/bin/env bash
# setup-vibe.sh — thin wrapper for the Python setup orchestrator.
# Model profile defaults (--with-profile-defaults) are applied by vibe_toolkit.setup.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 is required." >&2
  exit 1
fi
export PYTHONPATH="$SCRIPT_DIR${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m vibe_toolkit.setup "$@"
