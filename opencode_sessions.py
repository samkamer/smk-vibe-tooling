#!/usr/bin/env python3
"""Shared read-only helpers for OpenCode session databases."""

import json
import sqlite3
from pathlib import Path
from urllib.parse import quote


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise FileNotFoundError(f"OpenCode database not found at: {db_path}")
    uri = f"file:{quote(str(db_path.resolve()))}?mode=ro"
    return sqlite3.connect(uri, uri=True)


def has_column(conn: sqlite3.Connection, table: str, column: str) -> bool:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return any(row[1] == column for row in rows)


def expand_with_subagents(conn: sqlite3.Connection, root_ids: list[str]) -> list[str]:
    """Return root IDs plus all recursively linked child sessions."""
    if not has_column(conn, "session", "parent_id"):
        return list(dict.fromkeys(root_ids))

    all_ids = list(dict.fromkeys(root_ids))
    seen = set(all_ids)
    frontier = list(all_ids)
    while frontier:
        placeholders = ",".join("?" for _ in frontier)
        rows = conn.execute(
            f"SELECT id FROM session WHERE parent_id IN ({placeholders})",
            frontier,
        ).fetchall()
        next_frontier = []
        for (child_id,) in rows:
            if child_id and child_id not in seen:
                seen.add(child_id)
                all_ids.append(child_id)
                next_frontier.append(child_id)
        frontier = next_frontier
    return all_ids


def assistant_intervals(conn: sqlite3.Connection, session_ids: list[str]) -> tuple[list[tuple[int, int]], int]:
    if not session_ids:
        return [], 0
    placeholders = ",".join("?" for _ in session_ids)
    rows = conn.execute(
        f"SELECT time_created, data FROM message WHERE session_id IN ({placeholders})",
        session_ids,
    ).fetchall()

    intervals = []
    turns = 0
    for row_created, raw_data in rows:
        try:
            data = json.loads(raw_data)
        except (TypeError, json.JSONDecodeError):
            continue
        if data.get("role") != "assistant":
            continue
        turns += 1
        time_info = data.get("time") or {}
        try:
            start_ms = int(time_info.get("created") or row_created or 0)
            end_ms = int(time_info.get("completed") or 0)
        except (TypeError, ValueError):
            continue
        if end_ms > start_ms > 0:
            intervals.append((start_ms, end_ms))
    return intervals, turns


def summed_interval_ms(intervals: list[tuple[int, int]]) -> int:
    return sum(end - start for start, end in intervals)


def union_interval_ms(intervals: list[tuple[int, int]]) -> int:
    if not intervals:
        return 0
    total = 0
    ordered = sorted(intervals)
    current_start, current_end = ordered[0]
    for start, end in ordered[1:]:
        if start > current_end:
            total += current_end - current_start
            current_start, current_end = start, end
        else:
            current_end = max(current_end, end)
    return total + current_end - current_start


def fetch_recent_root_sessions(conn: sqlite3.Connection, limit: int = 20) -> list[str]:
    """Return root session IDs ordered newest first, up to ``limit`` (0 = all)."""
    where = "WHERE parent_id IS NULL" if has_column(conn, "session", "parent_id") else ""
    sql = f"SELECT id FROM session {where} ORDER BY time_created DESC"
    params: list[int] = []
    if limit > 0:
        sql += " LIMIT ?"
        params.append(limit)
    return [row[0] for row in conn.execute(sql, params).fetchall() if row[0]]
