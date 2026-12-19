#!/usr/bin/env bash
# Real-OpenCode smoke flow for CI: isolated HOME/XDG, setup-vibe, guard, and
# model setup. Works with OpenCode v1.19.6 and latest v2; v2 validation uses
# `config_io validate` (which invokes `--standalone` on v2 / `--pure` on v1).
set -euo pipefail

TOOLKIT_DIR="${TOOLKIT_DIR:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"
work_root="${TMPDIR:-/tmp}"
if git -C "$work_root" rev-parse --show-toplevel >/dev/null 2>&1; then
  echo "Note: TMPDIR ($work_root) is inside a git work tree; using /tmp for the smoke workspace." >&2
  work_root=/tmp
fi
export TMPDIR="$work_root"
WORK="$(mktemp -d "$work_root/vibe-ci-smoke.XXXXXX")"
cleanup() {
  rm -rf "$WORK"
}
trap cleanup EXIT

export HOME="$WORK/home"
export XDG_CONFIG_HOME="$HOME/.config"
export XDG_DATA_HOME="$HOME/.local/share"
export XDG_CACHE_HOME="$HOME/.cache"
export XDG_STATE_HOME="$HOME/.local/state"
export SNAP_REAL_HOME="$HOME"
export TOOLKIT_DIR
export PYTHONPATH="$TOOLKIT_DIR${PYTHONPATH:+:$PYTHONPATH}"
unset OPENROUTER_API_KEY
unset SETUP_MODEL_CHOICES_FROM_WRAPPER

mkdir -p "$HOME" "$WORK/bin"
command -v opencode >/dev/null 2>&1 || {
  echo "Error: opencode CLI not found on PATH" >&2
  exit 1
}

if ! reported_full="$(opencode --version 2>&1)"; then
  echo "Error: opencode --version failed: $reported_full" >&2
  exit 1
fi
reported="${reported_full%%$'\n'*}"
reported_version="$(printf '%s\n' "$reported" | sed -n 's/.*\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\).*/\1/p' | head -n 1)"
if [ -z "$reported_version" ]; then
  echo "Error: could not parse opencode version from: $reported" >&2
  exit 1
fi
reported_major="${reported_version%%.*}"
expected_major="${OPENCODE_EXPECTED_MAJOR:-$reported_major}"
if [ "$reported_major" != "$expected_major" ]; then
  echo "Error: expected OpenCode major $expected_major, got $reported_version" >&2
  exit 1
fi
if [ -n "${OPENCODE_EXPECTED_VERSION:-}" ] && [ "$reported_version" != "$OPENCODE_EXPECTED_VERSION" ]; then
  echo "Error: expected OpenCode $OPENCODE_EXPECTED_VERSION, got $reported_version" >&2
  exit 1
fi
echo "OpenCode $reported_version (major $reported_major)"

cat > "$WORK/bin/fake_recommend.py" <<'PY'
import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--engine-select", action="store_true")
parser.add_argument("--output", required=True)
parser.add_argument("--recent")
parser.add_argument("--no-zdr-ok", action="store_true")
args = parser.parse_args()
Path(args.output).write_text(
    json.dumps(
        {
            "complex": "anthropic/claude-sonnet-4.6",
            "routine": "deepseek/deepseek-v3.2",
            "explore": "deepseek/deepseek-v3.2",
        }
    )
    + "\n",
    encoding="utf-8",
)
PY
export VIBE_RECOMMEND_CMD="$WORK/bin/fake_recommend.py"

make_project() {
  mkdir -p "$1"
  git -C "$1" init -q
}

assert_config() {
  python3 - "$@" <<'PY'
import json
import sys
from pathlib import Path

config_path, major, mode = sys.argv[1], sys.argv[2], sys.argv[3]
config = json.loads(Path(config_path).read_text(encoding="utf-8"))
if mode in ("model", "setup") and "model" not in config:
    raise SystemExit(f"{mode}: missing model key in {config_path}")
if mode == "model":
    if major == "2":
        assert "agents" in config and "agent" not in config
    else:
        assert "agent" in config and "agents" not in config
elif mode == "guard":
    if major == "2":
        assert isinstance(config.get("permissions"), list)
        assert "permission" not in config
        assert "agents" in config
    else:
        assert isinstance(config.get("permission"), dict)
        assert "permissions" not in config
        assert "agent" in config
    assert "docs/agent-policy.md" in config.get("instructions", [])
elif mode == "setup":
    if major == "2":
        assert "permissions" in config and "agents" in config
    else:
        assert "permission" in config and "agent" in config
else:
    raise SystemExit(f"unknown mode: {mode}")
PY
}

model_project="$WORK/project-model"
make_project "$model_project"
model_output="$(cd "$WORK" && "$TOOLKIT_DIR/setup-model-choices.sh" --project-root "$model_project")"
printf '%s\n' "$model_output"
printf '%s\n' "$model_output" | grep -q "Verified: candidate OpenCode config schema is valid."
assert_config "$model_project/opencode.jsonc" "$expected_major" model

guard_project="$WORK/project-guard"
make_project "$guard_project"
if ! guard_output="$(cd "$WORK" && "$TOOLKIT_DIR/guard-project.py" --project-root "$guard_project" --install-commands 2>&1)"; then
  printf '%s\n' "$guard_output" >&2
  echo "Guard failure diagnostics: opencode $(opencode --version 2>&1 || true)" >&2
  if [ -f "$guard_project/opencode.jsonc" ]; then
    echo "--- $guard_project/opencode.jsonc ---" >&2
    cat "$guard_project/opencode.jsonc" >&2
  fi
  exit 1
fi
printf '%s\n' "$guard_output"
printf '%s\n' "$guard_output" | grep -q "permission format: v${expected_major}"
assert_config "$guard_project/opencode.jsonc" "$expected_major" guard
test -f "$guard_project/.opencode/commands/handoff.md"
test -f "$guard_project/.opencode/commands/review-design.md"
test -f "$guard_project/.opencode/commands/review-code.md"
test -f "$guard_project/.opencode/commands/ux-review.md"

setup_project="$WORK/project-setup"
make_project "$setup_project"
setup_output="$(cd "$WORK" && "$TOOLKIT_DIR/setup-vibe.sh" --yes-apply --project-root "$setup_project" --toolkit-dir "$TOOLKIT_DIR")"
printf '%s\n' "$setup_output"
printf '%s\n' "$setup_output" | grep -q "Config validated: OK"
assert_config "$setup_project/opencode.jsonc" "$expected_major" setup
test -f "$setup_project/candidate_models.json"
test -f "$setup_project/docs/agent-policy.md"
test -f "$setup_project/.opencode/commands/handoff.md"
test -f "$setup_project/.opencode/commands/resume-auto.md"
test -f "$setup_project/.opencode/commands/guard-project.md"
test ! -f "$setup_project/.opencode/commands/review-code.md"
test ! -f "$setup_project/.opencode/commands/ux-review.md"
test ! -d "$setup_project/wiki"

setup_practices_project="$WORK/project-setup-practices"
make_project "$setup_practices_project"
setup_practices_output="$(cd "$WORK" && "$TOOLKIT_DIR/setup-vibe.sh" --yes-apply --install-practices --project-root "$setup_practices_project" --toolkit-dir "$TOOLKIT_DIR")"
printf '%s\n' "$setup_practices_output"
printf '%s\n' "$setup_practices_output" | grep -q "Config validated: OK"
assert_config "$setup_practices_project/opencode.jsonc" "$expected_major" setup
test -f "$setup_practices_project/.opencode/commands/review-code.md"
test -f "$setup_practices_project/.opencode/commands/ux-review.md"
test -f "$setup_practices_project/.opencode/commands/analyse-requirements.md"
test -f "$setup_practices_project/wiki/index.md"

(cd "$setup_project" && python3 -m vibe_toolkit.config_io validate "$setup_project/opencode.jsonc")

echo "Smoke flow passed for OpenCode $reported_version with isolated HOME"
