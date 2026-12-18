#!/usr/bin/env python3
"""
Measure assistant message duration for OpenCode sessions.

union mode merges overlapping intervals; sum mode adds each interval independently.
"""

import argparse
import sys
from pathlib import Path

from vibe_toolkit.config_io import get_opencode_home
from vibe_toolkit.sessions import (
    assistant_intervals,
    connect_readonly,
    expand_with_subagents,
    fetch_recent_root_sessions,
    summed_interval_ms,
    union_interval_ms,
)
from toolkit_version import TOOLKIT_VERSION


def format_duration(ms: int) -> str:
    total_secs = int(round(ms / 1000.0))
    mins, secs = divmod(total_secs, 60)
    hours, mins = divmod(mins, 60)
    if hours > 0:
        return f"{hours}h {mins:02d}m {secs:02d}s"
    return f"{mins}m {secs:02d}s"


def measure_session(conn, session_id: str, include_subs: bool, mode: str):
    target_ids = expand_with_subagents(conn, [session_id]) if include_subs else [session_id]
    intervals, turns = assistant_intervals(conn, target_ids)
    duration_ms = union_interval_ms(intervals) if mode == "union" else summed_interval_ms(intervals)
    return duration_ms, turns, intervals


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Calculate assistant message duration per OpenCode session."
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
        "--no-subs",
        action="store_true",
        help="Measure only the root session ID without including child sessions.",
    )
    parser.add_argument(
        "--mode",
        choices=("union", "sum"),
        default="union",
        help="union: merge overlapping intervals (default); sum: add intervals independently.",
    )
    parser.add_argument(
        "--last",
        type=int,
        default=1,
        metavar="N",
        help=(
            "With no session IDs, measure the N most recent root sessions "
            "(default: 1)."
        ),
    )
    parser.add_argument(
        "session_ids",
        nargs="*",
        help=(
            "OpenCode session IDs (ses_...). Defaults to the most recent root "
            "session(s) when omitted."
        ),
    )
    args = parser.parse_args()

    if args.last < 1:
        parser.error("--last must be a positive integer.")

    try:
        conn = connect_readonly(args.db)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1

    with conn:
        session_ids = args.session_ids
        if not session_ids:
            session_ids = fetch_recent_root_sessions(conn, args.last)
            if not session_ids:
                print(
                    "No root sessions found in the database; nothing to measure.",
                    file=sys.stderr,
                )
                return 0
        print(f"DURATION MODE: {args.mode}")
        print(f"{'SESSION ID':<30} {'TURNS':>7} {'ACTIVE MINUTES':>16} {'FORMATTED':>14}")
        print("-" * 71)
        grand_ms = 0
        grand_turns = 0
        grand_intervals = []
        for sid in session_ids:
            ms, turns, intervals = measure_session(conn, sid, not args.no_subs, args.mode)
            grand_turns += turns
            grand_intervals.extend(intervals)
            if args.mode == "sum":
                grand_ms += ms
            print(f"{sid:<30} {turns:>7} {ms / 60000.0:>15.1f}m {format_duration(ms):>14}")

        if args.mode == "union":
            grand_ms = union_interval_ms(grand_intervals)

        if len(session_ids) > 1:
            print("-" * 71)
            print(f"{'TOTAL (ALL LISTED)':<30} {grand_turns:>7} {grand_ms / 60000.0:>15.1f}m {format_duration(grand_ms):>14}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
