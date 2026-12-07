#!/usr/bin/env python3
"""
Compare OpenCode session cost, corrected token breakdown, per-turn averages,
and non-overlapping active compute time between a single continuous session
and a list of handoff sessions.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from opencode_sessions import connect_readonly, expand_with_subagents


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
    }


def _accumulate_message(acc: dict, session_id: str, row_created, data: dict) -> None:
    if data.get("role") != "assistant":
        return

    acc["turns"] += 1
    acc["cost_usd"] += float(data.get("cost") or 0.0)

    tokens = data.get("tokens") or {}
    raw_input = int(tokens.get("input") or 0)
    acc["output_tokens"] += int(tokens.get("output") or 0)
    acc["reasoning_tokens"] += int(tokens.get("reasoning") or 0)

    cache = tokens.get("cache") or {}
    acc["uncached_input_tokens"] += raw_input
    acc["cache_read_tokens"] += int(cache.get("read") or 0)
    acc["cache_write_tokens"] += int(cache.get("write") or 0)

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
    }


def _note_missing_roots(root_session_ids: list[str], found_sessions: set[str]) -> None:
    missing = [sid for sid in root_session_ids if sid not in found_sessions]
    if missing:
        print(f"Warning: Session IDs not found in DB: {', '.join(missing)}", file=sys.stderr)


def fetch_session_metrics_groups(
    conn: sqlite3.Connection,
    groups: dict[str, list[str]],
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
                _accumulate_message(acc, session_id, row_created, data)

    for key, acc in accumulators.items():
        _note_missing_roots(groups[key], acc["found_sessions"])

    return {key: _finalize_metrics(acc) for key, acc in accumulators.items()}


def fetch_session_metrics(conn: sqlite3.Connection, root_session_ids: list[str]) -> dict:
    return fetch_session_metrics_groups(conn, {"group": root_session_ids})["group"]


def list_recent_sessions(
    conn: sqlite3.Connection,
    limit: int = 50,
    directory: str | None = None,
    all_rows: bool = False,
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

    where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""
    parent_select = "s.parent_id" if has_parent else "NULL"

    query = f"""
        SELECT
            s.id,
            {parent_select} AS parent_id,
            s.title,
            datetime(s.time_created / 1000, 'unixepoch', 'localtime') AS created
        FROM session s
        {where_sql}
        ORDER BY s.time_created DESC
    """
    rows = conn.execute(query, params).fetchall()

    visible = []
    for sid, parent_id, title, created in rows:
        if not all_rows and parent_id:
            continue
        visible.append((sid, parent_id, title, created))
        if limit > 0 and len(visible) >= limit:
            break

    metrics_by_session = fetch_session_metrics_groups(
        conn,
        {sid: [sid] for sid, _, _, _ in visible},
    )

    print(f"{'SESSION ID':<28} {'PARENT':<14} {'CREATED':<20} {'SUBS':>4} {'TURNS':>6} {'COMPUTE':>10}  TITLE")
    print("-" * 118)
    for sid, parent_id, title, created in visible:
        metrics = metrics_by_session[sid]
        parent_short = (parent_id[:12] + "..") if parent_id else "-"
        clean_title = (title or "(untitled)").replace("\n", " ")[:36]
        print(
            f"{sid:<28} {parent_short:<14} {created:<20} {metrics['child_sessions']:>4} "
            f"{metrics['turns']:>6} {format_duration(metrics['compute_seconds']):>10}  {clean_title}"
        )
    print(f"\nShowing {len(visible)} session(s).")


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


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare OpenCode continuous session vs. handoff sessions from opencode.db."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path.home() / ".local" / "share" / "opencode" / "opencode.db",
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
        default=50,
        help="Maximum sessions to show with --list (default: 50; pass 0 for all).",
    )
    parser.add_argument(
        "--dir",
        help="Filter --list to sessions launched from this project directory or its subdirectories.",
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
    args = parser.parse_args()

    try:
        conn = connect_readonly(args.db)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1

    with conn:
        if args.list:
            list_recent_sessions(conn, limit=args.limit, directory=args.dir, all_rows=args.all_rows)
            return 0

        if not args.continuous or not args.handoff:
            parser.error("Provide --continuous <session_id> and --handoff <id1> <id2> ..., or use --list.")

        cont_metrics = fetch_session_metrics(conn, [args.continuous])
        handoff_metrics = fetch_session_metrics(conn, args.handoff)
        print_comparison(cont_metrics, handoff_metrics)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())