#!/usr/bin/env python3
"""
Simulate exact USD costs across candidate OpenRouter models and two-tier
(Primary + Cheap Explore/Routine) pairings using actual token profiles from opencode.db,
and audit configured OpenRouter slugs in opencode.jsonc for deprecations.
"""

import argparse
import json
import re
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote


CANDIDATE_MODELS = [
    # Anthropic Claude 4.6 / 4.5
    "anthropic/claude-sonnet-4.6",
    "anthropic/claude-opus-4.6",
    "anthropic/claude-haiku-4.5",
    # OpenAI GPT-5.4
    "openai/gpt-5.4",
    "openai/gpt-5.4-mini",
    # Google Gemini 3 / 3.1
    "google/gemini-3.1-pro-preview",
    "google/gemini-3-flash-preview",
    # Qwen 3 Coder & Qwen 3.5
    "qwen/qwen3-coder",
    "qwen/qwen3-coder-next",
    "qwen/qwen3.5-plus-02-15",
    "qwen/qwen3.5-397b-a17b",
    "qwen/qwen3.5-flash-02-23",
    # DeepSeek V3.2
    "deepseek/deepseek-v3.2",
]


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(f"OpenCode database not found at: {db_path}")
    uri = f"file:{quote(str(db_path.resolve()))}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def strip_jsonc(text: str) -> str:
    """Remove // line comments, /* block comments */, and trailing commas from JSONC."""
    pattern = re.compile(
        r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*[\s\S]*?\*/',
        re.MULTILINE,
    )
    no_comments = pattern.sub(lambda m: m.group(1) if m.group(1) else "", text)
    no_trailing_commas = re.sub(r",(\s*[}\]])", r"\1", no_comments)
    return no_trailing_commas


def extract_configured_models(config_path: Path) -> list[tuple[str, str]]:
    """Return list of (config_key_path, model_id) tuples from opencode.jsonc."""
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found at: {config_path}")

    raw = config_path.read_text(encoding="utf-8")
    cfg = json.loads(strip_jsonc(raw))
    found: list[tuple[str, str]] = []

    for top_key in ("model", "small_model"):
        val = cfg.get(top_key)
        if isinstance(val, str) and val.strip():
            found.append((top_key, val.strip()))

    agents = cfg.get("agent")
    if isinstance(agents, dict):
        for agent_name, agent_cfg in agents.items():
            if isinstance(agent_cfg, dict) and not agent_cfg.get("disable", False):
                m = agent_cfg.get("model")
                if isinstance(m, str) and m.strip():
                    found.append((f"agent.{agent_name}.model", m.strip()))

    return found


def check_config_models(config_path: Path, pricing: dict[str, dict[str, float]]) -> int:
    try:
        entries = extract_configured_models(config_path)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Error reading {config_path}: {exc}", file=sys.stderr)
        return 1

    if not entries:
        print(f"No active model entries found in {config_path}.")
        return 0

    print(f"AUDITING CONFIGURED MODELS IN: {config_path}")
    print(f"{'CONFIG KEY':<26} {'MODEL SLUG':<36} {'STATUS':<10} {'IN / C.RD / OUT ($/M)'}")
    print("=" * 98)

    has_missing = False
    for key_path, raw_model in entries:
        slug = raw_model.removeprefix("openrouter/")
        if not raw_model.startswith("openrouter/") and slug not in pricing:
            print(f"{key_path:<26} {raw_model:<36} {'NON-OR':<10} (Direct provider model; skipped)")
            continue

        if slug in pricing:
            r = pricing[slug]
            rates_str = f"${r['in']*1e6:.2f} / ${r['cache_read']*1e6:.3f} / ${r['out']*1e6:.2f}"
            print(f"{key_path:<26} {slug:<36} {'OK':<10} {rates_str}")
        else:
            has_missing = True
            print(f"{key_path:<26} {slug:<36} {'MISSING!':<10} Not in live OpenRouter catalog (deprecated?)")

    print("-" * 98)
    if has_missing:
        print("WARNING: One or more configured models were not found on OpenRouter.", file=sys.stderr)
        return 2

    print("All configured OpenRouter models are active and valid.")
    return 0


def expand_with_subagents(conn: sqlite3.Connection, root_ids: list[str]) -> tuple[set[str], set[str]]:
    root_set = set(root_ids)
    all_ids = list(dict.fromkeys(root_ids))
    frontier = list(all_ids)
    while frontier:
        placeholders = ",".join("?" for _ in frontier)
        rows = conn.execute(
            f"SELECT id, title, parent_id FROM session WHERE parent_id IN ({placeholders})",
            frontier,
        ).fetchall()
        next_frontier = []
        for cid, title, pid in rows:
            t = (title or "").lower()
            if cid not in all_ids and pid and ("subagent)" in t or t.startswith("@")):
                all_ids.append(cid)
                next_frontier.append(cid)
        frontier = next_frontier
    sub_set = set(all_ids) - root_set
    return root_set, sub_set


def extract_workload(conn: sqlite3.Connection, root_ids: list[str]) -> dict:
    root_set, sub_set = expand_with_subagents(conn, root_ids)
    all_ids = list(root_set | sub_set)
    placeholders = ",".join("?" for _ in all_ids)
    rows = conn.execute(
        f"SELECT session_id, data FROM message WHERE session_id IN ({placeholders})",
        all_ids,
    ).fetchall()

    buckets = {
        "root": {"fresh_in": 0, "cache_read": 0, "cache_write": 0, "out": 0, "reason": 0, "turns": 0},
        "sub": {"fresh_in": 0, "cache_read": 0, "cache_write": 0, "out": 0, "reason": 0, "turns": 0},
    }

    for sid, raw in rows:
        try:
            data = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            continue
        if data.get("role") != "assistant":
            continue

        target = buckets["root"] if sid in root_set else buckets["sub"]
        tokens = data.get("tokens") or {}
        cache = tokens.get("cache") or {}

        raw_in = int(tokens.get("input") or 0)
        c_read = int(cache.get("read") or 0)
        c_write = int(cache.get("write") or 0)

        target["turns"] += 1
        target["fresh_in"] += max(0, raw_in - c_read)
        target["cache_read"] += c_read
        target["cache_write"] += c_write
        target["out"] += int(tokens.get("output") or 0)
        target["reason"] += int(tokens.get("reasoning") or 0)

    return buckets


def fetch_openrouter_pricing() -> dict[str, dict[str, float]]:
    url = "https://openrouter.ai/api/v1/models"
    req = urllib.request.Request(url, headers={"User-Agent": "opencode-model-sim/1.1"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    pricing_map: dict[str, dict[str, float]] = {}
    for item in payload.get("data", []):
        mid = item.get("id")
        p = item.get("pricing") or {}
        if not mid:
            continue
        in_price = float(p.get("prompt") or 0.0)
        out_price = float(p.get("completion") or 0.0)
        c_read = float(p.get("input_cache_read") or (in_price * 0.1))
        c_write = float(p.get("input_cache_write") or in_price)
        pricing_map[mid] = {
            "in": in_price,
            "out": out_price,
            "cache_read": c_read,
            "cache_write": c_write,
        }
    return pricing_map


def calc_bucket_cost(b: dict, rates: dict[str, float]) -> float:
    return (
        b["fresh_in"] * rates["in"]
        + b["cache_read"] * rates["cache_read"]
        + b["cache_write"] * rates["cache_write"]
        + (b["out"] + b["reason"]) * rates["out"]
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Simulate USD cost of OpenCode sessions and audit opencode.jsonc models."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path.home() / ".local" / "share" / "opencode" / "opencode.db",
        help="Path to opencode.db",
    )
    parser.add_argument(
        "--check-config",
        action="store_true",
        help="Verify that models configured in opencode.jsonc still exist on OpenRouter.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path.home() / ".config" / "opencode" / "opencode.jsonc",
        help="Path to opencode.jsonc for --check-config (default: ~/.config/opencode/opencode.jsonc).",
    )
    parser.add_argument(
        "session_ids",
        nargs="*",
        help="One or more root session IDs to use as the workload profile.",
    )
    parser.add_argument(
        "--models",
        nargs="+",
        default=CANDIDATE_MODELS,
        help="OpenRouter model IDs (without 'openrouter/' prefix) to evaluate.",
    )
    args = parser.parse_args()

    if not args.check_config and not args.session_ids:
        parser.error("Provide one or more session_ids, or run with --check-config.")

    try:
        pricing = fetch_openrouter_pricing()
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        print(f"Error fetching OpenRouter catalog: {exc}", file=sys.stderr)
        return 1

    audit_status = 0
    if args.check_config:
        audit_status = check_config_models(args.config, pricing)
        if not args.session_ids:
            return audit_status
        print()

    try:
        conn = connect_readonly(args.db)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1

    with conn:
        buckets = extract_workload(conn, args.session_ids)

    r, s = buckets["root"], buckets["sub"]
    print("WORKLOAD PROFILE (FROM OPENCODE.DB)")
    print(f"  Root turns:      {r['turns']:,} | Fresh In: {r['fresh_in']:,} | Cache Read: {r['cache_read']:,} | Cache Write: {r['cache_write']:,} | Out+Reason: {r['out'] + r['reason']:,}")
    print(f"  Sub-agent turns: {s['turns']:,} | Fresh In: {s['fresh_in']:,} | Cache Read: {s['cache_read']:,} | Cache Write: {s['cache_write']:,} | Out+Reason: {s['out'] + s['reason']:,}\n")

    results = []
    for mid in args.models:
        if mid not in pricing:
            print(f"Warning: '{mid}' not found in live OpenRouter catalog; skipping.", file=sys.stderr)
            continue
        rates = pricing[mid]
        root_usd = calc_bucket_cost(r, rates)
        sub_usd = calc_bucket_cost(s, rates)
        results.append((root_usd + sub_usd, root_usd, sub_usd, mid, rates))

    if not results:
        print("Error: none of the requested models were found in the OpenRouter catalog.", file=sys.stderr)
        return 1 if audit_status == 0 else audit_status

    results.sort(key=lambda x: x[0])

    print(f"{'MODEL ID':<34} {'IN $/M':>8} {'C.RD $/M':>9} {'OUT $/M':>8} {'ROOT $':>9} {'SUBS $':>9} {'TOTAL $':>10}")
    print("=" * 93)
    for total_usd, root_usd, sub_usd, mid, rates in results:
        print(
            f"{mid:<34} "
            f"${rates['in']*1e6:>6.2f} "
            f"${rates['cache_read']*1e6:>7.3f} "
            f"${rates['out']*1e6:>6.2f} "
            f"${root_usd:>7.2f} "
            f"${sub_usd:>7.2f} "
            f"${total_usd:>8.2f}"
        )

    if len(results) >= 2:
        cheapest = results[0]
        print("\nHYBRID / HANDOFF ROUTING EXAMPLES:")
        for _, root_usd, _, primary_mid, _ in results:
            if primary_mid == cheapest[3]:
                continue
            hybrid_sub = root_usd + cheapest[2]
            hybrid_handoff = (0.4 * root_usd + 0.6 * cheapest[1]) + cheapest[2]
            print(
                f"  Primary={primary_mid} + Sub/Routine={cheapest[3]}: "
                f"Tiered Subs=${hybrid_sub:.2f} | 60/40 Handoff Split=${hybrid_handoff:.2f}"
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())