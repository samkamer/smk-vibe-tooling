#!/usr/bin/env python3
"""Single source of truth for the toolkit version and OpenCode compatibility.

The toolkit major version tracks the OpenCode line it is built for:
``1.x`` targets OpenCode v1, ``2.x`` adds native OpenCode v2 support while
remaining compatible with OpenCode v1. Compatibility is always determined by
``opencode --version``; never probe schema support with ``debug config --pure``
(removed in OpenCode v2).
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

VERSION_FILE = Path(__file__).resolve().parent / "VERSION"
_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def read_toolkit_version(path: Path | None = None) -> str:
    """Return the toolkit version from VERSION, or a dev placeholder."""
    try:
        text = (path or VERSION_FILE).read_text(encoding="utf-8")
    except OSError:
        return "0.0.0-dev"
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    return "0.0.0-dev"


TOOLKIT_VERSION = read_toolkit_version()
TOOLKIT_MAJOR = int(TOOLKIT_VERSION.split(".", 1)[0]) if TOOLKIT_VERSION[0].isdigit() else 0


@dataclass(frozen=True)
class OpenCodeInfo:
    """Detected OpenCode installation."""

    binary: str | None
    version: str | None
    major: int | None

    @property
    def available(self) -> bool:
        return self.binary is not None

    @property
    def is_v1(self) -> bool:
        return self.major == 1

    @property
    def is_v2(self) -> bool:
        return self.major == 2


def detect_opencode(executable: str | None = None) -> OpenCodeInfo:
    """Detect the installed OpenCode version via ``opencode --version``."""
    candidate = executable or shutil.which("opencode")
    binary = shutil.which(candidate) if candidate else None
    if not binary:
        return OpenCodeInfo(None, None, None)
    try:
        result = subprocess.run(
            [binary, "--version"],
            text=True,
            capture_output=True,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return OpenCodeInfo(binary, None, None)

    output = f"{result.stdout or ''}\n{result.stderr or ''}"
    match = _VERSION_RE.search(output)
    if not match:
        return OpenCodeInfo(binary, None, None)
    return OpenCodeInfo(binary, match.group(0), int(match.group(1)))


def summary() -> str:
    """Return a one-line toolkit + OpenCode version summary."""
    info = detect_opencode()
    if not info.available:
        opencode = "opencode not found"
    elif info.version:
        opencode = f"opencode {info.version}"
    else:
        opencode = "opencode version unknown"
    return f"vibe-toolkit {TOOLKIT_VERSION} ({opencode})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show toolkit and OpenCode compatibility.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument(
        "--major",
        action="store_true",
        help="Print only the detected OpenCode major version (empty when unknown).",
    )
    args = parser.parse_args(argv)

    info = detect_opencode()
    if args.major:
        print(info.major if info.major is not None else "")
        return 0
    if args.json:
        print(
            json.dumps(
                {
                    "toolkit_version": TOOLKIT_VERSION,
                    "toolkit_major": TOOLKIT_MAJOR,
                    "opencode": {
                        "binary": info.binary,
                        "version": info.version,
                        "major": info.major,
                    },
                }
            )
        )
    else:
        print(summary())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
