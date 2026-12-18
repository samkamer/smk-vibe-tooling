#!/usr/bin/env python3
"""Compatibility shim for session SQLite helpers in ``vibe_toolkit.sessions``."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from vibe_toolkit.sessions import (  # noqa: E402,F401
    assistant_intervals,
    connect_readonly,
    expand_with_subagents,
    fetch_recent_root_sessions,
    has_column,
    summed_interval_ms,
    union_interval_ms,
)
