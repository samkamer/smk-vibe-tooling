"""Command installation (local and global)."""

from __future__ import annotations

import argparse
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .catalogs import (
    COMMAND_CATALOG,
    COMMAND_GROUP_NAMES,
    COMMAND_TAG_NAMES,
    DOCUMENTED_OPENCODE_BUILTIN_COMMANDS,
    TOOLKIT_DIR,
    CommandSpec,
    normalize_command_name,
    select_commands,
)
from .config_io import config_home
from .fsutil import atomic_write_bytes, backup_file, next_backup_path, timestamp_now
from .version import TOOLKIT_VERSION
from .wiki import WikiScaffoldError, scaffold_wiki, validate_scaffold_paths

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
    specs: tuple[CommandSpec, ...] = COMMAND_CATALOG,
    template_dir: Path = TOOLKIT_DIR,
) -> InstallReport:
    """Install project-local commands into ``<root>/.opencode/commands``."""
    report = install_commands(
        project_commands_dir(root),
        dry_run=dry_run,
        on_conflict=on_conflict,
        specs=specs,
        template_dir=template_dir,
        changes=changes,
    )
    warn_report(report, on_conflict=on_conflict)
    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="setup-commands.sh",
        description="Install toolkit slash command templates locally or globally.",
    )
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--local", action="store_true", help="Install project-local commands (default).")
    scope.add_argument("--global", dest="global_scope", action="store_true", help="Install global commands.")
    parser.add_argument("--project-root", type=Path, default=None, help="Project root for --local.")
    parser.add_argument("--group", choices=COMMAND_GROUP_NAMES, help="Select a catalog group.")
    parser.add_argument("--tag", choices=COMMAND_TAG_NAMES, help="Select commands by tag.")
    parser.add_argument("--commands", metavar="NAME[,NAME...]", help="Select exact command names.")
    parser.add_argument("--all", dest="all_commands", action="store_true", help="Select all catalog commands.")
    parser.add_argument("--install-wiki", action="store_true", help="Install wiki-tagged commands (project scaffold for local scope).")
    parser.add_argument("--no-wiki", action="store_true", help="Exclude wiki-tagged commands/scaffold.")
    parser.add_argument("--list", action="store_true", help="List catalog selection and installed status.")
    parser.add_argument("-n", "--dry-run", action="store_true", help="Show planned changes without writing.")
    parser.add_argument(
        "--exclude",
        action="store_true",
        help="Add .opencode/ and .handoff.md to .git/info/exclude (local scope).",
    )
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


def _list_command_selection(specs: tuple[CommandSpec, ...], target_dir: Path) -> None:
    for spec in specs:
        target = target_dir / spec.filename
        if not target.is_file():
            status = "missing"
        else:
            template = TOOLKIT_DIR / spec.filename
            if template.is_file() and target.read_bytes() == template.read_bytes():
                status = "installed"
            else:
                status = "customized"
        tags = f" [{', '.join(spec.tags)}]" if spec.tags else ""
        print(f"/{spec.name} ({spec.group}{tags}): {status}")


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
    if args.exclude and args.global_scope:
        parser.error("--exclude is only valid with --local")
    if args.exclude and args.list:
        parser.error("--exclude cannot be used with --list")

    selector_flags = [
        args.group is not None,
        args.tag is not None,
        args.commands is not None,
        args.all_commands,
        args.install_wiki,
    ]
    if sum(selector_flags) > 1:
        parser.error("select only one of --group, --tag, --commands, --all, --install-wiki")
    if args.install_wiki and args.no_wiki:
        parser.error("--install-wiki and --no-wiki are mutually exclusive")
    if args.no_wiki and args.tag == "wiki":
        parser.error("--tag wiki and --no-wiki are mutually exclusive")

    names: tuple[str, ...] | None = None
    if args.commands is not None:
        raw_names = [part.strip() for part in args.commands.split(",") if part.strip()]
        if not raw_names:
            parser.error("--commands requires at least one command name")
        normalized = [normalize_command_name(name) for name in raw_names]
        known = {spec.name for spec in COMMAND_CATALOG}
        unknown = [name for name in normalized if name not in known]
        if unknown:
            parser.error(f"unknown command name(s): {', '.join(unknown)}")
        names = tuple(normalized)

    explicit_selector = any(selector_flags)
    if args.list and not explicit_selector:
        selected = COMMAND_CATALOG
    elif args.all_commands:
        selected = COMMAND_CATALOG
    elif args.group is not None:
        selected = select_commands(groups=(args.group,))
    elif args.tag is not None:
        selected = select_commands(tags=(args.tag,))
    elif args.install_wiki:
        selected = select_commands(tags=("wiki",))
    elif names is not None:
        selected = select_commands(names=names)
    else:
        selected = select_commands(groups=("workflow",))
    if args.no_wiki:
        selected = select_commands(specs=selected, exclude_tags=("wiki",))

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
    if args.list:
        _list_command_selection(selected, target_dir)
        return 0
    if not selected:
        print("Error: no commands match the requested selection.", file=sys.stderr)
        return 1

    exclude: tuple[str, Path] | None = None
    if args.exclude:
        try:
            validate_templates()
        except FileNotFoundError as exc:
            print(f"Error: missing template file: {exc}", file=sys.stderr)
            return 1
        exclude = resolve_git_exclude(root)
        if exclude is None:
            print(
                "Error: --exclude requested, but current directory is not a Git repository.",
                file=sys.stderr,
            )
            return 1

    include_scaffold = (
        not args.global_scope
        and not args.no_wiki
        and any("wiki" in spec.tags for spec in selected)
    )
    if include_scaffold:
        try:
            validate_scaffold_paths(root)
        except WikiScaffoldError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    try:
        report = install_commands(
            target_dir,
            dry_run=args.dry_run,
            on_conflict=on_conflict,
            specs=selected,
            template_dir=TOOLKIT_DIR,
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

    if include_scaffold:
        scaffold_changes: list[str] = []
        try:
            scaffold_wiki(
                root,
                dry_run=args.dry_run,
                on_conflict=on_conflict,
                changes=scaffold_changes,
            )
        except WikiScaffoldError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        prefix = "[dry-run] " if args.dry_run else ""
        for line in scaffold_changes:
            print(f"{prefix}{line}")

    if args.exclude and exclude is not None:
        if args.dry_run:
            print(
                f"[dry-run] Ensure .opencode/ and .handoff.md in {exclude[0]}"
            )
        else:
            try:
                raw, added = write_git_exclude(root)
            except OSError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            for pattern in added:
                print(f"Added to {raw}: {pattern}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
