#!/usr/bin/env python3
"""
Compare OpenCode session cost, corrected token breakdown, per-turn averages,
and non-overlapping active compute time between a single continuous session
and a list of handoff sessions.
"""

import argparse
import importlib.util
import json
import sqlite3
import sys
import time
from pathlib import Path

from vibe_toolkit.config_io import get_opencode_home
from vibe_toolkit.sessions import connect_readonly, expand_with_subagents
from toolkit_version import TOOLKIT_VERSION


def _new_metrics_accumulator(root_session_ids: list[str]) -> dict:
    return {
        "root_ids": list(dict.fromkeys(root_session_ids)),
        "root_set": set(root_session_ids),
        "found_sessions": set(),
        "root_turns": 0,
        "turns": 0,
        "cost_usd": 0.0,
        "uncached_input_tokens": 0,
        "cache_read_tokens": 0,
        "cache_write_tokens": 0,
        "output_tokens": 0,
        "reasoning_tokens": 0,
        "root_compute_ms": 0,
        "auto_turns": 0,
        "estimated_cost_usd": 0.0,
    }


def _accumulate_message(
    acc: dict,
    session_id: str,
    row_created,
    data: dict,
    estimate_rates: dict[str, float] | None = None,
) -> None:
    if data.get("role") != "assistant":
        return

    recorded_cost = float(data.get("cost") or 0.0)
    acc["turns"] += 1
    acc["cost_usd"] += recorded_cost

    tokens = data.get("tokens") or {}
    raw_input = int(tokens.get("input") or 0)
    output = int(tokens.get("output") or 0)
    reasoning = int(tokens.get("reasoning") or 0)
    acc["output_tokens"] += output
    acc["reasoning_tokens"] += reasoning

    cache = tokens.get("cache") or {}
    cache_read = int(cache.get("read") or 0)
    cache_write = int(cache.get("write") or 0)
    acc["uncached_input_tokens"] += raw_input
    acc["cache_read_tokens"] += cache_read
    acc["cache_write_tokens"] += cache_write

    model_id = str(data.get("modelID") or "")
    if estimate_rates is not None and recorded_cost == 0.0 and model_id.startswith("openrouter/auto"):
        acc["auto_turns"] += 1
        acc["estimated_cost_usd"] += (
            raw_input * estimate_rates["in"]
            + cache_read * estimate_rates["cache_read"]
            + cache_write * estimate_rates["cache_write"]
            + (output + reasoning) * estimate_rates["out"]
        )

    if session_id in acc["root_set"]:
        acc["root_turns"] += 1
        time_info = data.get("time") or {}
        try:
            start_ms = int(time_info.get("created") or row_created or 0)
            end_ms = int(time_info.get("completed") or 0)
        except (TypeError, ValueError):
            return
        if end_ms > start_ms > 0:
            acc["root_compute_ms"] += end_ms - start_ms


def _finalize_metrics(acc: dict) -> dict:
    root_session_ids = acc["root_ids"]
    root_set = acc["root_set"]
    found_sessions = acc["found_sessions"]
    total_tokens = (
        acc["uncached_input_tokens"]
        + acc["cache_read_tokens"]
        + acc["cache_write_tokens"]
        + acc["output_tokens"]
        + acc["reasoning_tokens"]
    )
    total_prompt_tokens = acc["uncached_input_tokens"] + acc["cache_read_tokens"] + acc["cache_write_tokens"]
    cache_hit_pct = (
        acc["cache_read_tokens"] / total_prompt_tokens * 100.0
        if total_prompt_tokens > 0
        else 0.0
    )
    total_turns = acc["turns"]
    root_turns = acc["root_turns"]
    avg_tokens_per_turn = (total_tokens / total_turns) if total_turns > 0 else 0.0
    avg_uncached_per_turn = (acc["uncached_input_tokens"] / total_turns) if total_turns > 0 else 0.0
    avg_output_per_turn = (acc["output_tokens"] / total_turns) if total_turns > 0 else 0.0
    avg_sec_per_root_turn = ((acc["root_compute_ms"] / 1000.0) / root_turns) if root_turns > 0 else 0.0
    found_roots = [sid for sid in root_session_ids if sid in found_sessions]

    return {
        "root_sessions": len(found_roots),
        "child_sessions": max(0, len(found_sessions) - len(found_roots)),
        "root_turns": root_turns,
        "turns": total_turns,
        "cost_usd": acc["cost_usd"],
        "uncached_input_tokens": acc["uncached_input_tokens"],
        "cache_read_tokens": acc["cache_read_tokens"],
        "cache_write_tokens": acc["cache_write_tokens"],
        "output_tokens": acc["output_tokens"],
        "reasoning_tokens": acc["reasoning_tokens"],
        "total_tokens": total_tokens,
        "cache_hit_pct": cache_hit_pct,
        "avg_tokens_per_turn": avg_tokens_per_turn,
        "avg_uncached_per_turn": avg_uncached_per_turn,
        "avg_output_per_turn": avg_output_per_turn,
        "compute_seconds": acc["root_compute_ms"] / 1000.0,
        "avg_sec_per_root_turn": avg_sec_per_root_turn,
        "auto_turns": acc["auto_turns"],
        "estimated_cost_usd": acc["estimated_cost_usd"],
    }


def _note_missing_roots(root_session_ids: list[str], found_sessions: set[str]) -> None:
    missing = [sid for sid in root_session_ids if sid not in found_sessions]
    if missing:
        print(f"Warning: Session IDs not found in DB: {', '.join(missing)}", file=sys.stderr)


def fetch_session_metrics_groups(
    conn: sqlite3.Connection,
    groups: dict[str, list[str]],
    estimate_rates: dict[str, float] | None = None,
) -> dict[str, dict]:
    expanded = {key: expand_with_subagents(conn, root_ids) for key, root_ids in groups.items()}
    all_session_ids = list(dict.fromkeys(sid for ids in expanded.values() for sid in ids))
    if not all_session_ids:
        return {key: _finalize_metrics(_new_metrics_accumulator(groups[key])) for key in groups}

    accumulators = {key: _new_metrics_accumulator(root_ids) for key, root_ids in groups.items()}
    session_to_groups: dict[str, list[str]] = {}
    for key, ids in expanded.items():
        for session_id in ids:
            session_to_groups.setdefault(session_id, []).append(key)

    placeholders = ",".join("?" for _ in all_session_ids)
    rows = conn.execute(
        f"""
        SELECT session_id, time_created, data
        FROM message
        WHERE session_id IN ({placeholders})
        ORDER BY time_created ASC
        """,
        all_session_ids,
    ).fetchall()

    for session_id, row_created, raw_data in rows:
        try:
            data = json.loads(raw_data)
        except (TypeError, json.JSONDecodeError):
            data = None

        for key in session_to_groups.get(session_id, []):
            acc = accumulators[key]
            acc["found_sessions"].add(session_id)
            if data is not None:
                _accumulate_message(acc, session_id, row_created, data, estimate_rates)

    for key, acc in accumulators.items():
        _note_missing_roots(groups[key], acc["found_sessions"])

    return {key: _finalize_metrics(acc) for key, acc in accumulators.items()}


def fetch_session_metrics(
    conn: sqlite3.Connection,
    root_session_ids: list[str],
    estimate_rates: dict[str, float] | None = None,
) -> dict:
    return fetch_session_metrics_groups(
        conn, {"group": root_session_ids}, estimate_rates=estimate_rates
    )["group"]


_SCHEMA_VERSION = 1

_UNITS = {
    "cost_usd": "USD",
    "uncached_input_tokens": "tokens",
    "cache_read_tokens": "tokens",
    "cache_write_tokens": "tokens",
    "output_tokens": "tokens",
    "reasoning_tokens": "tokens",
    "total_tokens": "tokens",
    "cache_hit_pct": "percent",
    "avg_tokens_per_turn": "tokens/turn",
    "avg_uncached_per_turn": "tokens/turn",
    "avg_output_per_turn": "tokens/turn",
    "compute_seconds": "seconds",
    "avg_sec_per_root_turn": "seconds/turn",
    "estimated_cost_usd": "USD",
}


def _metrics_with_units(m: dict) -> dict:
    """Return a copy of a finalized metrics dict with explicit unit annotations."""
    out: dict = {}
    for key, value in m.items():
        out[key] = {"value": value, "unit": _UNITS[key]} if key in _UNITS else value
    return out


def _shorten_path(path: str | None, width: int = 34) -> str:
    """Abbreviate a long directory path, keeping the most specific trailing parts."""
    if not path:
        return "-"
    if len(path) <= width:
        return path
    return "..." + path[-(width - 3):]


def list_recent_sessions(
    conn: sqlite3.Connection,
    limit: int = 50,
    directory: str | None = None,
    all_rows: bool = False,
    since_ms: int | None = None,
    estimate_rates: dict[str, float] | None = None,
    estimate_model: str | None = None,
) -> None:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(session)").fetchall()}
    has_dir = "directory" in cols
    has_parent = "parent_id" in cols

    where_clauses = []
    params: list = []

    if directory and has_dir:
        resolved = str(Path(directory).expanduser().resolve())
        escaped = resolved.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where_clauses.append("(s.directory = ? OR s.directory LIKE ? ESCAPE '\\')")
        params.extend([resolved, f"{escaped}/%"])
    elif directory and not has_dir:
        print("Warning: 'directory' column not found in session table; showing all directories.", file=sys.stderr)

    if since_ms is not None:
        where_clauses.append("s.time_created >= ?")
        params.append(since_ms)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    parent_select = "s.parent_id" if has_parent else "NULL"
    dir_select = "s.directory" if has_dir else "NULL"

    query = f"""
        SELECT
            s.id,
            {parent_select} AS parent_id,
            s.title,
            datetime(s.time_created / 1000, 'unixepoch', 'localtime') AS created,
            {dir_select} AS directory
        FROM session s
        {where_sql}
        ORDER BY s.time_created DESC
    """
    rows = conn.execute(query, params).fetchall()

    visible = []
    for sid, parent_id, title, created, session_dir in rows:
        if not all_rows and parent_id:
            continue
        visible.append((sid, parent_id, title, created, session_dir))
        if limit > 0 and len(visible) >= limit:
            break

    metrics_by_session = fetch_session_metrics_groups(
        conn,
        {sid: [sid] for sid, _, _, _, _ in visible},
        estimate_rates=estimate_rates,
    )

    if estimate_rates:
        print(
            f"{'SESSION ID':<28} {'CREATED':<19} {'SUBS':>4} {'TURNS':>6} "
            f"{'COST':>9} {'EST':>9} {'COMPUTE':>10}  {'DIRECTORY':<34}  TITLE"
        )
        print("-" * 150)
    else:
        print(
            f"{'SESSION ID':<28} {'CREATED':<19} {'SUBS':>4} {'TURNS':>6} "
            f"{'COST':>9} {'COMPUTE':>10}  {'DIRECTORY':<34}  TITLE"
        )
        print("-" * 140)
    total_cost = 0.0
    total_estimate = 0.0
    total_turns = 0
    for sid, parent_id, title, created, session_dir in visible:
        metrics = metrics_by_session[sid]
        total_cost += metrics["cost_usd"]
        total_estimate += metrics["estimated_cost_usd"]
        total_turns += metrics["turns"]
        clean_title = (title or "(untitled)").replace("\n", " ")[:36]
        est_col = (
            f" ${metrics['estimated_cost_usd']:>7.4f}" if estimate_rates else ""
        )
        print(
            f"{sid:<28} {created:<19} {metrics['child_sessions']:>4} {metrics['turns']:>6} "
            f"${metrics['cost_usd']:>7.4f}{est_col} {format_duration(metrics['compute_seconds']):>10}  "
            f"{_shorten_path(session_dir):<34}  {clean_title}"
        )
    footer = (
        f"\nShowing {len(visible)} session(s). "
        f"Total cost: ${total_cost:.4f} | Total turns: {total_turns:,}"
    )
    if estimate_rates:
        footer += (
            f" | Estimated auto cost: ${total_estimate:.4f} (priced as {estimate_model})"
        )
    print(footer)


def list_recent_sessions_json(
    conn: sqlite3.Connection,
    limit: int = 50,
    directory: str | None = None,
    all_rows: bool = False,
    since_ms: int | None = None,
    estimate_rates: dict[str, float] | None = None,
    estimate_model: str | None = None,
) -> None:
    """Print a stable versioned JSON listing of recent sessions to stdout.

    Diagnostic warnings are still emitted on stderr so stdout remains
    machine-parseable.
    """
    cols = {row[1] for row in conn.execute("PRAGMA table_info(session)").fetchall()}
    has_dir = "directory" in cols
    has_parent = "parent_id" in cols

    where_clauses = []
    params: list = []

    if directory and has_dir:
        resolved = str(Path(directory).expanduser().resolve())
        escaped = resolved.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where_clauses.append("(s.directory = ? OR s.directory LIKE ? ESCAPE '\\')")
        params.extend([resolved, f"{escaped}/%"])
    elif directory and not has_dir:
        print(
            "Warning: 'directory' column not found in session table; showing all directories.",
            file=sys.stderr,
        )

    if since_ms is not None:
        where_clauses.append("s.time_created >= ?")
        params.append(since_ms)

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    parent_select = "s.parent_id" if has_parent else "NULL"
    dir_select = "s.directory" if has_dir else "NULL"

    query = f"""
        SELECT
            s.id,
            {parent_select} AS parent_id,
            s.title,
            datetime(s.time_created / 1000, 'unixepoch', 'localtime') AS created,
            {dir_select} AS directory
        FROM session s
        {where_sql}
        ORDER BY s.time_created DESC
    """
    rows = conn.execute(query, params).fetchall()

    visible = []
    for sid, parent_id, title, created, session_dir in rows:
        if not all_rows and parent_id:
            continue
        visible.append((sid, parent_id, title, created, session_dir))
        if limit > 0 and len(visible) >= limit:
            break

    metrics_by_session = fetch_session_metrics_groups(
        conn,
        {sid: [sid] for sid, _, _, _, _ in visible},
        estimate_rates=estimate_rates,
    )

    sessions_out = []
    for sid, parent_id, title, created, session_dir in visible:
        m = metrics_by_session[sid]
        sessions_out.append({
            "session_id": sid,
            "parent_id": parent_id,
            "title": title or "",
            "created": created,
            "directory": session_dir or "",
            "child_sessions": m["child_sessions"],
            "root_turns": m["root_turns"],
            "turns": m["turns"],
            "cost_usd": {"value": round(m["cost_usd"], 6), "unit": "USD"},
            "estimated_cost_usd": {"value": round(m["estimated_cost_usd"], 6), "unit": "USD"},
            "auto_turns": m["auto_turns"],
            "estimate_model": estimate_model,
            "uncached_input_tokens": {"value": m["uncached_input_tokens"], "unit": "tokens"},
            "cache_read_tokens": {"value": m["cache_read_tokens"], "unit": "tokens"},
            "cache_write_tokens": {"value": m["cache_write_tokens"], "unit": "tokens"},
            "output_tokens": {"value": m["output_tokens"], "unit": "tokens"},
            "reasoning_tokens": {"value": m["reasoning_tokens"], "unit": "tokens"},
            "total_tokens": {"value": m["total_tokens"], "unit": "tokens"},
            "cache_hit_pct": {"value": round(m["cache_hit_pct"], 4), "unit": "percent"},
            "compute_seconds": {"value": round(m["compute_seconds"], 3), "unit": "seconds"},
        })

    output = {
        "schema_version": _SCHEMA_VERSION,
        "count": len(sessions_out),
        "sessions": sessions_out,
    }
    print(json.dumps(output, indent=2))


def format_duration(seconds: float) -> str:
    mins, secs = divmod(int(round(seconds)), 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins:02d}m {secs:02d}s"
    return f"{mins}m {secs:02d}s"


def pct_delta(base: float, new: float) -> str:
    if base == 0:
        return "n/a"
    diff = ((new - base) / base) * 100.0
    sign = "+" if diff > 0 else ""
    return f"{sign}{diff:.1f}%"


def print_comparison(cont: dict, handoff: dict) -> None:
    rows = [
        ("User Sessions", f"{cont['root_sessions']}", f"{handoff['root_sessions']}", "-"),
        ("Sub-Agent Sessions", f"{cont['child_sessions']}", f"{handoff['child_sessions']}", "-"),
        ("Root Assistant Turns", f"{cont['root_turns']}", f"{handoff['root_turns']}", pct_delta(cont["root_turns"], handoff["root_turns"])),
        ("Total Assistant Turns", f"{cont['turns']}", f"{handoff['turns']}", pct_delta(cont["turns"], handoff["turns"])),
        ("Total Cost (USD)", f"${cont['cost_usd']:.4f}", f"${handoff['cost_usd']:.4f}", pct_delta(cont["cost_usd"], handoff["cost_usd"])),
        ("Fresh Uncached Input", f"{cont['uncached_input_tokens']:,}", f"{handoff['uncached_input_tokens']:,}", pct_delta(cont["uncached_input_tokens"], handoff["uncached_input_tokens"])),
        ("Cache Read Tokens", f"{cont['cache_read_tokens']:,}", f"{handoff['cache_read_tokens']:,}", pct_delta(cont["cache_read_tokens"], handoff["cache_read_tokens"])),
        ("Cache Write Tokens", f"{cont['cache_write_tokens']:,}", f"{handoff['cache_write_tokens']:,}", pct_delta(cont["cache_write_tokens"], handoff["cache_write_tokens"])),
        ("Output Tokens", f"{cont['output_tokens']:,}", f"{handoff['output_tokens']:,}", pct_delta(cont["output_tokens"], handoff["output_tokens"])),
        ("Reasoning Tokens", f"{cont['reasoning_tokens']:,}", f"{handoff['reasoning_tokens']:,}", pct_delta(cont["reasoning_tokens"], handoff["reasoning_tokens"])),
        ("All Tokens Combined", f"{cont['total_tokens']:,}", f"{handoff['total_tokens']:,}", pct_delta(cont["total_tokens"], handoff["total_tokens"])),
        ("Prompt Cache Hit Rate", f"{cont['cache_hit_pct']:.1f}%", f"{handoff['cache_hit_pct']:.1f}%", f"{handoff['cache_hit_pct'] - cont['cache_hit_pct']:+.1f} pp"),
        ("Avg Tokens / Turn", f"{cont['avg_tokens_per_turn']:,.0f}", f"{handoff['avg_tokens_per_turn']:,.0f}", pct_delta(cont["avg_tokens_per_turn"], handoff["avg_tokens_per_turn"])),
        ("Avg Uncached / Turn", f"{cont['avg_uncached_per_turn']:,.0f}", f"{handoff['avg_uncached_per_turn']:,.0f}", pct_delta(cont["avg_uncached_per_turn"], handoff["avg_uncached_per_turn"])),
        ("Avg Output / Turn", f"{cont['avg_output_per_turn']:,.0f}", f"{handoff['avg_output_per_turn']:,.0f}", pct_delta(cont["avg_output_per_turn"], handoff["avg_output_per_turn"])),
        ("Active Compute Time", format_duration(cont["compute_seconds"]), format_duration(handoff["compute_seconds"]), pct_delta(cont["compute_seconds"], handoff["compute_seconds"])),
        ("Avg Compute / Root Turn", format_duration(cont["avg_sec_per_root_turn"]), format_duration(handoff["avg_sec_per_root_turn"]), pct_delta(cont["avg_sec_per_root_turn"], handoff["avg_sec_per_root_turn"])),
    ]

    print(f"\n{'METRIC':<26} {'CONTINUOUS':>16} {'HANDOFF (SUM)':>16} {'DELTA':>10}")
    print("=" * 72)
    for label, c_val, h_val, delta in rows:
        print(f"{label:<26} {c_val:>16} {h_val:>16} {delta:>10}")

    saved = cont["cost_usd"] - handoff["cost_usd"]
    print("-" * 72)
    if saved > 0:
        print(f"Net Savings with Handoff: ${saved:.4f} ({pct_delta(cont['cost_usd'], handoff['cost_usd'])})")
    elif saved < 0:
        print(f"Net Extra Cost with Handoff: ${abs(saved):.4f} ({pct_delta(cont['cost_usd'], handoff['cost_usd'])})")


def comparison_to_json(cont: dict, handoff: dict) -> None:
    """Print a stable versioned JSON comparison of two sessions to stdout.

    Warnings and diagnostics are emitted on stderr.
    """

    def _metric_entry(label: str, cont_val, handoff_val, unit: str) -> dict:
        entry: dict = {"label": label, "unit": unit, "continuous": cont_val, "handoff": handoff_val}
        if isinstance(cont_val, (int, float)) and isinstance(handoff_val, (int, float)):
            if cont_val != 0:
                delta_pct = ((handoff_val - cont_val) / cont_val) * 100.0
                entry["delta_pct"] = round(delta_pct, 2)
            else:
                entry["delta_pct"] = None
        return entry

    metrics = [
        _metric_entry("root_sessions", cont["root_sessions"], handoff["root_sessions"], "sessions"),
        _metric_entry("child_sessions", cont["child_sessions"], handoff["child_sessions"], "sessions"),
        _metric_entry("root_turns", cont["root_turns"], handoff["root_turns"], "turns"),
        _metric_entry("turns", cont["turns"], handoff["turns"], "turns"),
        _metric_entry("cost_usd", round(cont["cost_usd"], 6), round(handoff["cost_usd"], 6), "USD"),
        _metric_entry("uncached_input_tokens", cont["uncached_input_tokens"], handoff["uncached_input_tokens"], "tokens"),
        _metric_entry("cache_read_tokens", cont["cache_read_tokens"], handoff["cache_read_tokens"], "tokens"),
        _metric_entry("cache_write_tokens", cont["cache_write_tokens"], handoff["cache_write_tokens"], "tokens"),
        _metric_entry("output_tokens", cont["output_tokens"], handoff["output_tokens"], "tokens"),
        _metric_entry("reasoning_tokens", cont["reasoning_tokens"], handoff["reasoning_tokens"], "tokens"),
        _metric_entry("total_tokens", cont["total_tokens"], handoff["total_tokens"], "tokens"),
        _metric_entry("cache_hit_pct", round(cont["cache_hit_pct"], 4), round(handoff["cache_hit_pct"], 4), "percent"),
        _metric_entry("avg_tokens_per_turn", round(cont["avg_tokens_per_turn"], 2), round(handoff["avg_tokens_per_turn"], 2), "tokens/turn"),
        _metric_entry("avg_uncached_per_turn", round(cont["avg_uncached_per_turn"], 2), round(handoff["avg_uncached_per_turn"], 2), "tokens/turn"),
        _metric_entry("avg_output_per_turn", round(cont["avg_output_per_turn"], 2), round(handoff["avg_output_per_turn"], 2), "tokens/turn"),
        _metric_entry("compute_seconds", round(cont["compute_seconds"], 3), round(handoff["compute_seconds"], 3), "seconds"),
        _metric_entry("avg_sec_per_root_turn", round(cont["avg_sec_per_root_turn"], 3), round(handoff["avg_sec_per_root_turn"], 3), "seconds/turn"),
    ]

    cost_saved = round(cont["cost_usd"] - handoff["cost_usd"], 6)
    output = {
        "schema_version": _SCHEMA_VERSION,
        "cost_saved_usd": {"value": cost_saved, "unit": "USD"},
        "metrics": metrics,
    }
    print(json.dumps(output, indent=2))


def load_estimate_rates(
    model_slug: str,
    cache_path: Path | None = None,
    offline: bool = False,
) -> tuple[str, dict[str, float]]:
    """Load catalog pricing for a model, reusing recommend-models' cache logic."""
    spec = importlib.util.spec_from_file_location(
        "recommend_models", Path(__file__).with_name("recommend-models.py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    if offline and cache_path is None:
        cache_path = module.default_catalog_cache_path()
    pricing = module.resolve_catalog_pricing(
        zdr=False,
        cache_path=cache_path,
        offline=offline,
        max_age_hours=24.0,
        refresh=False,
    )
    slug = model_slug.removeprefix("openrouter/")
    if slug not in pricing:
        raise KeyError(f"model '{slug}' not found in the OpenRouter catalog")
    return slug, pricing[slug]


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare OpenCode continuous session vs. handoff sessions from opencode.db."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vibe-toolkit {TOOLKIT_VERSION}",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=get_opencode_home() / "opencode.db",
        help="Path to opencode.db (default: ~/.local/share/opencode/opencode.db)",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List user session IDs, sub-agent counts, titles, and compute times.",
    )
    parser.add_argument(
        "--all-rows",
        action="store_true",
        help="Include raw sub-agent child rows in --list output.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help=(
            "Maximum sessions to show with --list (default: 50, or all sessions "
            "when --days is set). Pass 0 for all."
        ),
    )
    parser.add_argument(
        "--days",
        type=int,
        metavar="N",
        help="Only include sessions created within the last N days (with --list).",
    )
    parser.add_argument(
        "--dir",
        help="Filter --list to sessions launched from this project directory or its subdirectories.",
    )
    parser.add_argument(
        "--estimate-auto-cost",
        metavar="SLUG",
        help=(
            "With --list, estimate cost for zero-cost openrouter/auto messages using "
            "the catalog price of SLUG (e.g. deepseek/deepseek-v4.1-flash-1017)."
        ),
    )
    parser.add_argument(
        "--catalog-cache",
        type=Path,
        metavar="PATH",
        help="Catalog cache path used by --estimate-auto-cost (shared with recommend-models.py).",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Use only a cached catalog for --estimate-auto-cost; never contact OpenRouter.",
    )
    parser.add_argument(
        "-c",
        "--continuous",
        help="Single continuous session ID.",
    )
    parser.add_argument(
        "-H",
        "--handoff",
        nargs="+",
        help="One or more handoff session IDs (space-separated).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON (schema_version=1) instead of a human-readable table.",
    )
    args = parser.parse_args()

    # With no mode requested, default to a read-only recent-sessions listing.
    if not args.list and not args.continuous and not args.handoff:
        args.list = True

    since_ms = None
    if args.days is not None:
        if args.days <= 0:
            parser.error("--days must be a positive integer.")
        since_ms = int(time.time() * 1000) - args.days * 86400 * 1000

    limit = args.limit if args.limit is not None else (0 if args.days is not None else 50)

    estimate_rates = None
    estimate_model = None
    if args.estimate_auto_cost:
        if not args.list:
            parser.error("--estimate-auto-cost requires --list.")
        try:
            estimate_model, estimate_rates = load_estimate_rates(
                args.estimate_auto_cost,
                cache_path=args.catalog_cache,
                offline=args.offline,
            )
        except Exception as exc:
            print(f"Error loading catalog pricing: {exc}", file=sys.stderr)
            return 1
        print(
            f"Estimating zero-cost openrouter/auto messages as {estimate_model}.",
            file=sys.stderr,
        )

    try:
        conn = connect_readonly(args.db)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1

    with conn:
        if args.list:
            if args.json:
                list_recent_sessions_json(
                    conn,
                    limit=limit,
                    directory=args.dir,
                    all_rows=args.all_rows,
                    since_ms=since_ms,
                    estimate_rates=estimate_rates,
                    estimate_model=estimate_model,
                )
            else:
                list_recent_sessions(
                    conn,
                    limit=limit,
                    directory=args.dir,
                    all_rows=args.all_rows,
                    since_ms=since_ms,
                    estimate_rates=estimate_rates,
                    estimate_model=estimate_model,
                )
            return 0

        if not args.continuous or not args.handoff:
            parser.error("Provide --continuous <session_id> and --handoff <id1> <id2> ..., or use --list.")

        cont_metrics = fetch_session_metrics(conn, [args.continuous])
        handoff_metrics = fetch_session_metrics(conn, args.handoff)
        if args.json:
            comparison_to_json(cont_metrics, handoff_metrics)
        else:
            print_comparison(cont_metrics, handoff_metrics)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())