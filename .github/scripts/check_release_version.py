#!/usr/bin/env python3
"""Audit that a release tag matches VERSION and snapcraft.yaml."""

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SEMVER = re.compile(r"\d+\.\d+\.\d+")


def read_version_file(root: Path) -> str:
    path = root / "VERSION"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"error: cannot read {path}: {exc}")

    for line in text.splitlines():
        line = line.strip()
        if line:
            return line
    raise SystemExit(f"error: no version found in {path}")


def read_snapcraft_version(root: Path) -> str:
    path = root / "snapcraft.yaml"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"error: cannot read {path}: {exc}")

    match = re.search(r"^version:\s*['\"]?([^'\"\s#]+)", text, re.MULTILINE)
    if not match:
        raise SystemExit(f"error: no version field found in {path}")
    return match.group(1)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "tag",
        nargs="?",
        default="",
        help="Release tag, e.g. v1.0.5 (optional; validates semver only when omitted).",
    )
    parser.add_argument("--root", type=Path, default=REPO_ROOT, help="Repository root.")
    args = parser.parse_args()

    version = read_version_file(args.root)
    if not SEMVER.fullmatch(version):
        print(f"error: VERSION {version!r} is not X.Y.Z", file=sys.stderr)
        return 1

    snapcraft_version = read_snapcraft_version(args.root)
    if snapcraft_version != version:
        print(
            f"error: VERSION {version!r} does not match snapcraft version "
            f"{snapcraft_version!r}; keep them in sync",
            file=sys.stderr,
        )
        return 1

    tag = args.tag.strip()
    if not tag:
        print(
            f"audit ok: VERSION {version} matches snapcraft (no tag supplied)",
        )
        return 0

    tag_version = tag[1:] if tag.startswith("v") else tag
    if tag_version != version:
        print(
            f"error: tag {tag!r} does not match VERSION {version!r}; "
            "bump VERSION/snapcraft.yaml or re-tag",
            file=sys.stderr,
        )
        return 1

    print(f"audit ok: tag {tag} matches VERSION {version}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
