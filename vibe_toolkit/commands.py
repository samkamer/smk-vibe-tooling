"""Command installation (local and global)."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .catalogs import (
    COMMAND_CATALOG,
    DOCUMENTED_OPENCODE_BUILTIN_COMMANDS,
    TOOLKIT_DIR,
    CommandSpec,
)
from .config_io import config_home
from .fsutil import atomic_write_bytes, backup_file, next_backup_path, timestamp_now
from .version import TOOLKIT_VERSION

RUNTIME_LIMITATION = (
    "OpenCode built-in command enumeration is unavailable; collision checks use "
    "the toolkit's documented built-in list. Precedence: project "
    ".opencode/commands/ overrides global commands; confirm built-in shadowing "
    "on your installed OpenCode version."
)


class CommandInstallError(Exception):
    """Raised when command installation cannot proceed safely."""


@dataclass(frozen=True)
class Collision:
    kind: str
    command: str
    path: Path | None = None
    detail: str = ""


@dataclass
class InstallReport:
    target_dir: Path
    installed: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    backed_up: list[tuple[Path, Path]] = field(default_factory=list)
    collisions: list[Collision] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)


def project_commands_dir(project_root: Path) -> Path:
    return project_root / ".opencode" / "commands"


def global_commands_dir() -> Path:
    return config_home() / "opencode" / "commands"


def runtime_builtin_commands() -> set[str] | None:
    """Return runtime built-in command names, or None when unavailable."""
    return None


def parse_description(text: str) -> str:
    """Extract the frontmatter description from a command template."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for line in lines[1:]:
        stripped = line.strip()
        if stripped == "---":
            break
        if stripped.startswith("description:"):
            value = stripped.split(":", 1)[1].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            return value
    return ""


def _builtin_commands() -> tuple[set[str], list[str]]:
    runtime = runtime_builtin_commands()
    if runtime is None:
        return set(DOCUMENTED_OPENCODE_BUILTIN_COMMANDS), [RUNTIME_LIMITATION]
    return set(runtime), []


def detect_collisions(
    target_dir: Path,
    *,
    specs: tuple[CommandSpec, ...] = COMMAND_CATALOG,
    template_dir: Path = TOOLKIT_DIR,
) -> tuple[list[Collision], list[str]]:
    """Detect name/description collisions with existing user and built-in commands."""
    builtins, limitations = _builtin_commands()
    collisions: list[Collision] = []
    specs_by_filename = {spec.filename: spec for spec in specs}
    descriptions = {spec.description: spec.filename for spec in specs}

    if target_dir.is_dir():
        for existing in sorted(target_dir.iterdir()):
            if not existing.is_file() or existing.suffix != ".md":
                continue
            try:
                text = existing.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            description = parse_description(text)
            spec = specs_by_filename.get(existing.name)
            if spec is not None:
                source = template_dir / spec.filename
                try:
                    desired = source.read_bytes()
                    current = existing.read_bytes()
                except OSError:
                    desired, current = b"", b""
                if desired != current:
                    collisions.append(
                        Collision(
                            "name",
                            spec.filename,
                            existing,
                            description or "customized/outdated command file",
                        )
                    )
            elif description and description in descriptions:
                collisions.append(
                    Collision(
                        "description",
                        descriptions[description],
                        existing,
                        description,
                    )
                )

    for spec in specs:
        if spec.name in builtins:
            collisions.append(
                Collision(
                    "builtin",
                    spec.filename,
                    None,
                    "documented OpenCode built-in",
                )
            )
    return collisions, limitations


def warn_report(
    report: InstallReport,
    *,
    stream=None,
    on_conflict: str = "backup",
) -> None:
    """Emit collision and runtime-limitation notes to stderr."""
    stream = stream or sys.stderr
    skipped = set(report.skipped)
    for collision in report.collisions:
        target = collision.path or Path(collision.command)
        if collision.kind == "name":
            if target in skipped:
                print(
                    f"Warning: command collision: {target} is customized; preserved without overwriting.",
                    file=stream,
                )
            elif on_conflict == "backup":
                print(
                    f"Warning: command collision: {target} differs from the toolkit template; backing up before update.",
                    file=stream,
                )
            else:
                print(
                    f"Warning: command collision: {target} differs from the toolkit template.",
                    file=stream,
                )
        elif collision.kind == "description":
            print(
                f"Warning: command description collision: {target} has the same description as toolkit command {collision.command}.",
                file=stream,
            )
        elif collision.kind == "builtin":
            print(
                f"Warning: command name collision with OpenCode built-in: {collision.command} ({collision.detail}).",
                file=stream,
            )
    if report.limitations and (
        report.collisions or report.installed or report.backed_up
    ):
        for limitation in report.limitations:
            print(f"Note: {limitation}", file=stream)


def validate_templates(
    *,
    specs: tuple[CommandSpec, ...] = COMMAND_CATALOG,
    template_dir: Path = TOOLKIT_DIR,
) -> None:
    """Raise FileNotFoundError if any catalog template is missing."""
    for spec in specs:
        source = template_dir / spec.filename
        if not source.is_file():
            raise FileNotFoundError(source)


def install_commands(
    target_dir: Path,
    *,
    specs: tuple[CommandSpec, ...] = COMMAND_CATALOG,
    template_dir: Path = TOOLKIT_DIR,
    dry_run: bool = False,
    on_conflict: str = "backup",
    timestamp: str | None = None,
    changes: list[str] | None = None,
) -> InstallReport:
    """Install catalog commands into ``target_dir`` with backups and collision checks."""
    if on_conflict not in ("backup", "skip", "ask"):
        raise ValueError(f"unknown on_conflict policy: {on_conflict}")
    validate_templates(specs=specs, template_dir=template_dir)
    for spec in specs:
        target = target_dir / spec.filename
        if target.exists() and not target.is_file():
            raise CommandInstallError(
                f"command target is not a regular file: {target}"
            )

    collisions, limitations = detect_collisions(
        target_dir, specs=specs, template_dir=template_dir
    )
    report = InstallReport(
        target_dir=target_dir,
        collisions=collisions,
        limitations=list(limitations),
    )
    ts = timestamp or timestamp_now()
    backup_dir = target_dir / "backups"

    for spec in specs:
        source = template_dir / spec.filename
        content = source.read_bytes()
        target = target_dir / spec.filename
        if target.is_file() and target.read_bytes() == content:
            report.unchanged.append(target)
            continue

        customized = target.exists()
        action = on_conflict
        if customized and action == "ask":
            if sys.stdin.isatty():
                answer = input(f"Overwrite customized command {target}? [y/N] ")
                action = "backup" if answer.strip().lower() in ("y", "yes") else "skip"
            else:
                print(
                    f"Warning: --on-conflict ask requires an interactive terminal; preserving {target}.",
                    file=sys.stderr,
                )
                action = "skip"
        if customized and action == "skip":
            report.skipped.append(target)
            continue

        if dry_run:
            if customized:
                report.backed_up.append(
                    (target, next_backup_path(target, timestamp=ts, backup_dir=backup_dir))
                )
            report.installed.append(target)
            if changes is not None:
                changes.append(f"install {target}")
            continue

        parent = target_dir.parent
        dir_existed = target_dir.exists()
        parent_existed = parent.exists()
        target_dir.mkdir(parents=True, exist_ok=True)
        if not dir_existed:
            target_dir.chmod(0o755)
        if not parent_existed:
            parent.chmod(0o755)
        if customized:
            backup_dir_existed = backup_dir.exists()
            backup = backup_file(target, timestamp=ts, backup_dir=backup_dir)
            if not backup_dir_existed:
                backup_dir.chmod(0o700)
            report.backed_up.append((target, backup))
        atomic_write_bytes(target, content, mode=0o644)
        report.installed.append(target)
        if changes is not None:
            changes.append(f"install {target}")

    return report


def install_project_commands(
    root: Path,
    dry_run: bool,
    changes: list[str],
    *,
    on_conflict: str = "backup",
) -> InstallReport:
    """Install project-local commands into ``<root>/.opencode/commands``."""
    report = install_commands(
        project_commands_dir(root),
        dry_run=dry_run,
        on_conflict=on_conflict,
        changes=changes,
    )
    warn_report(report, on_conflict=on_conflict)
    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vibe-toolkit commands",
        description="Install toolkit slash command templates locally or globally.",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--local", action="store_true", help="Install project-local commands (default).")
    scope.add_argument("--global", dest="global_scope", action="store_true", help="Install global commands.")
    parser.add_argument("--project-root", type=Path, default=None, help="Project root for --local.")
    parser.add_argument("-n", "--dry-run", action="store_true", help="Show planned changes without writing.")
    parser.add_argument(
        "--on-conflict",
        choices=("backup", "skip", "ask"),
        default=None,
        help="Handling for customized existing files (default: backup).",
    )
    parser.add_argument(
        "--skip-customized",
        action="store_true",
        help="Preserve customized existing command files instead of updating them.",
    )
    parser.add_argument(
        "--ask",
        action="store_true",
        help="Ask before overwriting customized command files.",
    )
    parser.add_argument(
        "--check-templates",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vibe-toolkit {TOOLKIT_VERSION}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    on_conflict = args.on_conflict or "backup"
    if args.skip_customized:
        on_conflict = "skip"
    if args.ask:
        on_conflict = "ask"
    if args.global_scope and args.project_root is not None:
        parser.error("--project-root is only valid with --local")
    root = (args.project_root or Path.cwd()).expanduser().resolve()
    if args.check_templates:
        try:
            validate_templates()
        except FileNotFoundError as exc:
            print(f"Error: missing template file: {exc}", file=sys.stderr)
            return 1
        return 0
    if not args.global_scope and not root.is_dir():
        print(f"Error: project root not found: {root}", file=sys.stderr)
        return 1
    target_dir = global_commands_dir() if args.global_scope else project_commands_dir(root)
    try:
        report = install_commands(
            target_dir,
            dry_run=args.dry_run,
            on_conflict=on_conflict,
        )
    except FileNotFoundError as exc:
        print(f"Error: missing template file: {exc}", file=sys.stderr)
        return 1
    except CommandInstallError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    warn_report(report, on_conflict=on_conflict)

    if args.dry_run:
        print(f"[dry-run] Target directory: {target_dir}")
        for target, backup in report.backed_up:
            print(f"[dry-run] Backup: {target} -> {backup}")
        for target in report.installed:
            print(
                f"[dry-run] Install: {TOOLKIT_DIR / target.name} -> {target} (644)"
            )
        for target in report.skipped:
            print(f"[dry-run] Skip customized: {target}")
    else:
        for target, backup in report.backed_up:
            print(f"Backed up: {target} -> {backup}")
        for target in report.installed:
            print(f"Installed: {target}")
        for target in report.skipped:
            print(f"Preserved customized: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
