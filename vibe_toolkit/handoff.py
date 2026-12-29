"""Handoff command wrappers (project-local and global).

Post-install reporting decision: the legacy wrappers preserve their raw
`ls -la` (and local `git status -s`) output via ``report_project_commands``.
The additive `vibe commands` bridge (C4b) will intentionally replace that raw
listing with its existing structured install/backup/preserved summary instead
of preserving the shell listing.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import commands
from .version import summary

LOCAL_USAGE = """Usage: setup-handoff.sh [OPTIONS]

Install handoff/resume slash commands into ./.opencode/commands/.

Options:
  -n, --dry-run          Show planned changes without modifying files
  --exclude              Add .opencode/ and .handoff.md to .git/info/exclude
  --skip-customized      Preserve customized command files instead of updating
  --on-conflict MODE     backup (default), skip, or ask for customized files
  --version              Show toolkit and OpenCode versions
  -h, --help             Show this help message
"""

GLOBAL_USAGE = """Usage: global-handoff-setup.sh [OPTIONS]

Install handoff/resume slash commands globally into ~/.config/opencode/commands/.

Options:
  -n, --dry-run          Show planned changes without modifying files
  --skip-customized      Preserve customized command files instead of updating
  --on-conflict MODE     backup (default), skip, or ask for customized files
  --version              Show toolkit and OpenCode versions
  -h, --help             Show this help message
"""

GENERAL_USAGE = """Usage: python3 -m vibe_toolkit.handoff local|global [OPTIONS]

Run the project-local or global handoff command installer wrapper.
"""

GIT_EXCLUDE_PATTERNS = (".opencode/", ".handoff.md")


def resolve_git_exclude(project_root: Path) -> tuple[str, Path] | None:
    """Return the display path and resolved path for git info/exclude."""
    result = subprocess.run(
        ["git", "rev-parse", "--git-path", "info/exclude"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    raw = result.stdout.strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = project_root / path
    return raw, path


def write_git_exclude(
    project_root: Path,
    patterns: tuple[str, ...] = GIT_EXCLUDE_PATTERNS,
) -> tuple[str, list[str]]:
    """Append missing patterns to the repository's git info/exclude file."""
    resolved = resolve_git_exclude(project_root)
    if resolved is None:
        raise FileNotFoundError("not a git repository")
    raw, path = resolved
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(exist_ok=True)
    existing = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    added: list[str] = []
    for pattern in patterns:
        if pattern not in existing:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(f"{pattern}\n")
            existing.append(pattern)
            added.append(pattern)
    return raw, added


def report_project_commands(project_root: Path) -> int:
    """Print the legacy ls/git-status report after a local handoff install."""
    target = commands.project_commands_dir(project_root)
    sys.stdout.flush()
    result = subprocess.run(["ls", "-la", str(target)], check=False)
    if result.returncode != 0:
        return result.returncode
    probe = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=project_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if probe.returncode == 0:
        result = subprocess.run(["git", "status", "-s"], cwd=project_root, check=False)
        if result.returncode != 0:
            return result.returncode
    return 0


def _run_local(argv: list[str]) -> int:
    dry_run = False
    add_exclude = False
    forward: list[str] = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-n", "--dry-run"):
            dry_run = True
            forward.append("--dry-run")
        elif arg == "--exclude":
            add_exclude = True
        elif arg == "--skip-customized":
            forward.append("--skip-customized")
        elif arg == "--on-conflict":
            if index + 1 >= len(argv):
                print("Error: --on-conflict requires a value.", file=sys.stderr)
                return 1
            forward.extend(["--on-conflict", argv[index + 1]])
            index += 1
        elif arg.startswith("--on-conflict="):
            forward.extend(["--on-conflict", arg.split("=", 1)[1]])
        elif arg == "--version":
            print(summary())
            return 0
        elif arg in ("-h", "--help"):
            print(LOCAL_USAGE, end="")
            return 0
        else:
            print(f"Unknown option: {arg}", file=sys.stderr)
            print(LOCAL_USAGE, end="", file=sys.stderr)
            return 1
        index += 1

    project_root = Path.cwd()
    exclude: tuple[str, Path] | None = None
    if add_exclude:
        rc = commands.main(
            ["--local", "--project-root", str(project_root), "--check-templates"]
        )
        if rc:
            return rc
        exclude = resolve_git_exclude(project_root)
        if exclude is None:
            print(
                "Error: --exclude requested, but current directory is not a Git repository.",
                file=sys.stderr,
            )
            return 1

    rc = commands.main(
        [
            "--local",
            "--project-root",
            str(project_root),
            "--tag",
            "handoff",
            *forward,
        ]
    )
    if rc:
        return rc

    if dry_run:
        if add_exclude and exclude is not None:
            print(f"[dry-run] Ensure .opencode/ and .handoff.md in {exclude[0]}")
        return 0

    if add_exclude:
        raw, added = write_git_exclude(project_root)
        for pattern in added:
            print(f"Added to {raw}: {pattern}")

    return report_project_commands(project_root)


def _run_global(argv: list[str]) -> int:
    dry_run = False
    forward: list[str] = []
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-n", "--dry-run"):
            dry_run = True
            forward.append("--dry-run")
        elif arg == "--skip-customized":
            forward.append("--skip-customized")
        elif arg == "--on-conflict":
            if index + 1 >= len(argv):
                print("Error: --on-conflict requires a value.", file=sys.stderr)
                return 1
            forward.extend(["--on-conflict", argv[index + 1]])
            index += 1
        elif arg.startswith("--on-conflict="):
            forward.extend(["--on-conflict", arg.split("=", 1)[1]])
        elif arg == "--version":
            print(summary())
            return 0
        elif arg in ("-h", "--help"):
            print(GLOBAL_USAGE, end="")
            return 0
        else:
            print(f"Unknown option: {arg}", file=sys.stderr)
            print(GLOBAL_USAGE, end="", file=sys.stderr)
            return 1
        index += 1

    rc = commands.main(["--global", "--tag", "handoff", *forward])
    if rc:
        return rc
    if dry_run:
        return 0
    sys.stdout.flush()
    result = subprocess.run(
        ["ls", "-la", str(commands.global_commands_dir())], check=False
    )
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(GENERAL_USAGE, end="", file=sys.stderr)
        return 2
    if args[0] == "local":
        return _run_local(args[1:])
    if args[0] == "global":
        return _run_global(args[1:])
    if args[0] in ("-h", "--help"):
        print(GENERAL_USAGE, end="")
        return 0
    if args[0] == "--version":
        print(summary())
        return 0
    print(f"Unknown option: {args[0]}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
