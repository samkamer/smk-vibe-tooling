#!/usr/bin/env python3
"""
Measure true active LLM compute time (excluding idle gaps between turns/sessions)
from ~/.local/share/opencode/opencode.db for one or more OpenCode session IDs.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(f"OpenCode database not found at: {db_path}")
    uri = f"file:{quote(str(db_path.resolve()))}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def expand_with_subagents(conn: sqlite3.Connection, root_ids: list[str]) -> list[str]:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(session)").fetchall()}
    if "parent_id" not in cols:
        return list(dict.fromkeys(root_ids))

    all_ids = list(dict.fromkeys(root_ids))
    frontier = list(all_ids)
    while frontier:
        placeholders = ",".join("?" for _ in frontier)
        rows = conn.execute(
            f"SELECT id, title FROM session WHERE parent_id IN ({placeholders})",
            frontier,
        ).fetchall()
        next_frontier = []
        for child_id, title in rows:
            t = (title or "").lower()
            if child_id not in all_ids and ("subagent)" in t or t.startswith("@")):
                all_ids.append(child_id)
                next_frontier.append(child_id)
        frontier = next_frontier
    return all_ids


def measure_active_ms(conn: sqlite3.Connection, root_id: str, include_subs: bool) -> tuple[int, int]:
    target_ids = expand_with_subagents(conn, [root_id]) if include_subs else [root_id]
    placeholders = ",".join("?" for _ in target_ids)
    rows = conn.execute(
        f"SELECT time_created, data FROM message WHERE session_id IN ({placeholders})",
        target_ids,
    ).fetchall()

    total_ms = 0
    counted_turns = 0
    for row_created, raw_data in rows:
        try:
            data = json.loads(raw_data)
        except (TypeError, json.JSONDecodeError):
            continue

        if data.get("role") != "assistant":
            continue

        time_info = data.get("time") or {}
        start_ms = int(time_info.get("created") or row_created or 0)
        end_ms = int(time_info.get("completed") or 0)

        if end_ms > start_ms > 0:
            total_ms += end_ms - start_ms
            counted_turns += 1

    return total_ms, counted_turns


def format_duration(ms: int) -> str:
    total_secs = int(round(ms / 1000.0))
    mins, secs = divmod(total_secs, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins:02d}m {secs:02d}s"
    return f"{mins}m {secs:02d}s"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Calculate true active LLM compute time per OpenCode session."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=Path.home() / ".local" / "share" / "opencode" / "opencode.db",
        help="Path to opencode.db (default: ~/.local/share/opencode/opencode.db)",
    )
    parser.add_argument(
        "--no-subs",
        action="store_true",
        help="Measure only the root session ID without rolling up sub-agent durations.",
    )
    parser.add_argument(
        "session_ids",
        nargs="+",
        help="One or more OpenCode session IDs (ses_...).",
    )
    args = parser.parse_args()

    try:
        conn = connect_readonly(args.db)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1

    with conn:
        print(f"{'SESSION ID':<30} {'TURNS':>7} {'ACTIVE MINUTES':>16} {'FORMATTED':>14}")
        print("-" * 71)
        grand_ms = 0
        grand_turns = 0
        for sid in args.session_ids:
            ms, turns = measure_active_ms(conn, sid, include_subs=not args.no_subs)
            grand_ms += ms
            grand_turns += turns
            mins = ms / 60000.0
            print(f"{sid:<30} {turns:>7} {mins:>15.1f}m {format_duration(ms):>14}")

        if len(args.session_ids) > 1:
            print("-" * 71)
            print(f"{'TOTAL (ALL LISTED)':<30} {grand_turns:>7} {grand_ms / 60000.0:>15.1f}m {format_duration(grand_ms):>14}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())