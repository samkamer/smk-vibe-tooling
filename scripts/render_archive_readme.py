#!/usr/bin/env python3
"""Render the tarball README from the repository README.

The archive keeps repository-only docs out of the tarball, so rewrite links to
relocated docs and point repository-only links at the GitHub repository.
"""

from __future__ import annotations

import sys
from pathlib import Path

REPO_URL = "https://github.com/samkamer/smk-vibe-tooling/blob/main"
REPLACEMENTS = (
    ("](INSTALL_TARBALL.md)", "](docs/INSTALL_TARBALL.md)"),
    ("](guard-project.md)", "](docs/guard-project.md)"),
    ("](CHANGELOG.md)", "](docs/CHANGELOG.md)"),
    ("[INSTALL_SNAP.md](INSTALL_SNAP.md)", f"[INSTALL_SNAP.md]({REPO_URL}/INSTALL_SNAP.md)"),
    ("[contributors.md](contributors.md)", f"[contributors.md]({REPO_URL}/contributors.md)"),
    ("[SPEC.md](SPEC.md)", f"[SPEC.md]({REPO_URL}/SPEC.md)"),
)


def render(text: str) -> str:
    for old, new in REPLACEMENTS:
        text = text.replace(old, new)
    return text


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(
            "usage: render_archive_readme.py <source-readme> <dest-readme>",
            file=sys.stderr,
        )
        return 2
    source, destination = (Path(arg) for arg in args)
    destination.write_text(
        render(source.read_text(encoding="utf-8")), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
