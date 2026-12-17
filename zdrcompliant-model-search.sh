#!/usr/bin/env bash
# Quick, read-only search for OpenRouter models with Zero Data Retention (ZDR)
# endpoints. Lists the cheapest tool-capable models first.
#
# Usage:
#   ./zdrcompliant-model-search.sh          # tool-capable models only
#   ./zdrcompliant-model-search.sh --all    # include models without tool support
#
# Uses OPENROUTER_API_KEY, or the local OpenCode auth file when present, to
# also list the models available to your account. No files or configuration
# are modified. Requires network access.
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

usage() {
  cat <<'EOF'
Usage: zdrcompliant-model-search.sh [OPTIONS]

Search OpenRouter for models with Zero Data Retention (ZDR) endpoints.

Options:
  --all       Include models without tool-calling support
  --version   Show toolkit and OpenCode versions
  -h, --help  Show this help message
EOF
}

case "${1:-}" in
  -h|--help)
    usage
    exit 0
    ;;
  --version)
    exec python3 "$SCRIPT_DIR/toolkit_version.py"
    ;;
  --all)
    ;;
  "")
    ;;
  *)
    echo "Unknown option: $1" >&2
    usage >&2
    exit 2
    ;;
esac
if [ "$#" -gt 1 ]; then
  echo "Unexpected extra argument: $2" >&2
  usage >&2
  exit 2
fi

python3 - "$@" <<'PYEOF'
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

USER_AGENT = "opencode-zdr-check/1.1"
ZDR_URL = "https://openrouter.ai/api/v1/endpoints/zdr"
USER_URL = "https://openrouter.ai/api/v1/models/user"
TOOLS_ONLY = "--all" not in sys.argv[1:]


def resolve_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if key:
        return key
    auth_path = Path.home() / ".local" / "share" / "opencode" / "auth.json"
    if auth_path.exists():
        try:
            auth = json.loads(auth_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return ""
        entry = auth.get("openrouter") or {}
        return (entry.get("key") or entry.get("token") or "").strip()
    return ""


def fetch(url: str, key: str) -> list:
    headers = {"User-Agent": USER_AGENT}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8")).get("data", [])


def supports_tools(item: dict) -> bool:
    return "tools" in (item.get("supported_parameters") or [])


def price_row(item: dict):
    mid = item.get("model_id") or item.get("id")
    if not mid:
        return None
    p = item.get("pricing") or {}
    in_m = float(p.get("prompt") or 0) * 1e6
    out_m = float(p.get("completion") or 0) * 1e6
    if in_m <= 0 and out_m <= 0:
        return None
    return (in_m + out_m, in_m, out_m, mid, item.get("provider_name") or "")


def report(title: str, items: list) -> None:
    rows = []
    for item in items:
        if TOOLS_ONLY and not supports_tools(item):
            continue
        row = price_row(item)
        if row:
            rows.append(row)
    scope = "tool-capable, " if TOOLS_ONLY else ""
    print(f"=== {title} ({len(rows)} {scope}priced) ===")
    for _, in_m, out_m, mid, provider in sorted(rows)[:15]:
        suffix = f"  [{provider}]" if provider else ""
        print(f"  {mid:<44} in=${in_m:>6.2f}/M  out=${out_m:>6.2f}/M{suffix}")
    if not rows:
        print("  (none found)")
    print()


key = resolve_key()
try:
    report("Zero Data Retention endpoints", fetch(ZDR_URL, key))
except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
    print(f"Error fetching ZDR catalog: {exc}")

if key:
    try:
        report("Models available to your account", fetch(USER_URL, key))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        print(f"Error fetching account catalog: {exc}")
else:
    print("Tip: set OPENROUTER_API_KEY to also list models available to your account.")
PYEOF
