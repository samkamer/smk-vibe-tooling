"""Read-only search for OpenRouter models with ZDR endpoints."""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from .version import summary

USER_AGENT = "opencode-zdr-check/1.1"
ZDR_URL = "https://openrouter.ai/api/v1/endpoints/zdr"
USER_URL = "https://openrouter.ai/api/v1/models/user"

USAGE = """Usage: zdrcompliant-model-search.sh [OPTIONS]

Search OpenRouter for models with Zero Data Retention (ZDR) endpoints.

Options:
  --all       Include models without tool-calling support
  --version   Show toolkit and OpenCode versions
  -h, --help  Show this help message
"""

GENERAL_USAGE = """Usage: python3 -m vibe_toolkit.search [--all] [OPTIONS]

Search OpenRouter for models with Zero Data Retention (ZDR) endpoints.
"""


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


def report(title: str, items: list, *, tools_only: bool = True) -> None:
    rows = []
    for item in items:
        if tools_only and not supports_tools(item):
            continue
        row = price_row(item)
        if row:
            rows.append(row)
    scope = "tool-capable, " if tools_only else ""
    print(f"=== {title} ({len(rows)} {scope}priced) ===")
    for _, in_m, out_m, mid, provider in sorted(rows)[:15]:
        suffix = f"  [{provider}]" if provider else ""
        print(f"  {mid:<44} in=${in_m:>6.2f}/M  out=${out_m:>6.2f}/M{suffix}")
    if not rows:
        print("  (none found)")
    print()


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    first = args[0] if args else ""
    if first in ("-h", "--help"):
        print(USAGE, end="")
        return 0
    if first == "--version":
        print(summary())
        return 0
    if first not in ("", "--all"):
        print(f"Unknown option: {first}", file=sys.stderr)
        print(USAGE, end="", file=sys.stderr)
        return 2
    if len(args) > 1:
        print(f"Unexpected extra argument: {args[1]}", file=sys.stderr)
        print(USAGE, end="", file=sys.stderr)
        return 2
    tools_only = "--all" not in args

    key = resolve_key()
    try:
        report("Zero Data Retention endpoints", fetch(ZDR_URL, key), tools_only=tools_only)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        print(f"Error fetching ZDR catalog: {exc}")

    if key:
        try:
            report(
                "Models available to your account",
                fetch(USER_URL, key),
                tools_only=tools_only,
            )
        except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print(f"Error fetching account catalog: {exc}")
    else:
        print("Tip: set OPENROUTER_API_KEY to also list models available to your account.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
