"""Setup-vibe orchestration (L2 composer)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import catalogs, commands, wiki
from .config_io import validate_config_text
from .fsutil import atomic_write_text, default_file_mode
from .models import (
    DEFAULT_COMPLEX_MODEL,
    DEFAULT_EXPLORE_MODEL,
    DEFAULT_ROUTINE_MODEL,
    ModelSetupError,
    prepare_model_setup,
)
from .version import summary as version_summary

SEPARATOR = "━" * 54

USAGE = """Usage: setup-vibe.sh [OPTIONS]

Interactive setup for a new vibe coding toolkit project.

Options:
  -n, --dry-run            Show plan and exit; don't write anything
  --yes-apply              Skip confirmation and apply changes
  --global-models          Install models globally (default: local)
  --local-models           Install models locally (default)
  --global-commands        Install commands globally (default: local)
  --local-commands         Install commands locally (default)
  --install-practices      Also install practices commands and wiki scaffold
  --no-wiki                With --install-practices, omit wiki scaffold/commands
  --skip-customized        Preserve customized command/wiki files instead of updating
  --recent N               Root-session sample size (default: 20)
  --no-zdr-ok              Include non-ZDR models
  --project-root PATH      Project root (default: git top-level or cwd)
  --toolkit-dir PATH       Toolkit location (default: script directory)
  --version                Show toolkit and OpenCode versions
  -v, --verbose            Stream sub-tool output
  -h, --help               Show this help
"""


@dataclass
class Options:
    dry_run: bool = False
    yes_apply: bool = False
    global_models: bool = False
    global_commands: bool = False
    install_practices: bool = False
    no_wiki: bool = False
    skip_customized: bool = False
    verbose: bool = False
    recent: str = "20"
    no_zdr_ok: bool = False
    project_root: str = ""
    toolkit_dir: str = ""


def parse_args(argv: list[str]) -> Options | None:
    options = Options()
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-n", "--dry-run"):
            options.dry_run = True
        elif arg == "--yes-apply":
            options.yes_apply = True
        elif arg == "--global-models":
            options.global_models = True
        elif arg == "--local-models":
            options.global_models = False
        elif arg == "--global-commands":
            options.global_commands = True
        elif arg == "--local-commands":
            options.global_commands = False
        elif arg == "--install-practices":
            options.install_practices = True
        elif arg == "--no-wiki":
            options.no_wiki = True
        elif arg == "--skip-customized":
            options.skip_customized = True
        elif arg == "--no-zdr-ok":
            options.no_zdr_ok = True
        elif arg in ("-v", "--verbose"):
            options.verbose = True
        elif arg in ("-h", "--help"):
            print(USAGE, end="")
            return None
        elif arg == "--version":
            print(version_summary())
            return None
        elif arg in ("--recent", "--project-root", "--toolkit-dir"):
            if index + 1 >= len(argv):
                print(f"Error: {arg} requires a value.", file=sys.stderr)
                raise SystemExit(1)
            value = argv[index + 1]
            index += 1
            if arg == "--recent":
                options.recent = value
            elif arg == "--project-root":
                options.project_root = value
            else:
                options.toolkit_dir = value
        elif arg.startswith("--recent="):
            options.recent = arg.split("=", 1)[1]
        elif arg.startswith("--project-root="):
            options.project_root = arg.split("=", 1)[1]
        elif arg.startswith("--toolkit-dir="):
            options.toolkit_dir = arg.split("=", 1)[1]
        else:
            print(f"Unknown option: {arg}", file=sys.stderr)
            raise SystemExit(1)
        index += 1
    if options.no_wiki and not options.install_practices:
        print(
            "Error: --no-wiki requires --install-practices.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    return options


def _selected_specs(options: Options) -> tuple[catalogs.CommandSpec, ...]:
    groups = ("workflow", "practices") if options.install_practices else ("workflow",)
    exclude_tags = ("wiki",) if options.no_wiki else ()
    return catalogs.select_commands(groups=groups, exclude_tags=exclude_tags)


def _fallback_candidates() -> dict[str, str]:
    def slug(model: str) -> str:
        return model.removeprefix("openrouter/")

    return {
        "complex": slug(DEFAULT_COMPLEX_MODEL),
        "routine": slug(DEFAULT_ROUTINE_MODEL),
        "explore": slug(DEFAULT_EXPLORE_MODEL),
    }


def _quickstart_reference(toolkit_dir: Path) -> str:
    for candidate in (
        toolkit_dir / "docs" / "quickstart.md",
        toolkit_dir.parent / "docs" / "quickstart.md",
    ):
        if candidate.is_file():
            return str(candidate)
    return "docs/quickstart.md in the toolkit"


def _resolve_project_root(options: Options) -> Path:
    if options.project_root:
        return Path(options.project_root).expanduser().resolve()
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip()).resolve()
    print(
        "⚠ Warning: not in a git repository. .gitignore won't take effect until 'git init'.",
        file=sys.stderr,
    )
    return Path.cwd().resolve()


def resolve_models(
    toolkit_dir: Path,
    candidate_path: Path,
    *,
    recent: str,
    no_zdr_ok: bool,
    verbose: bool,
) -> int:
    recommend = os.environ.get("VIBE_RECOMMEND_CMD") or str(
        toolkit_dir / "recommend-models.py"
    )
    command = [
        sys.executable,
        recommend,
        "--engine-select",
        "--output",
        str(candidate_path),
        "--recent",
        recent,
    ]
    if no_zdr_ok:
        command.append("--no-zdr-ok")
    try:
        result = subprocess.run(
            command,
            text=True,
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        print(f"Error: could not run model recommender: {exc}", file=sys.stderr)
        return 1
    if result.stdout:
        sys.stdout.write(result.stdout)
    if verbose and result.stderr:
        sys.stdout.write(result.stderr)
    if result.returncode == 0:
        return 0
    if result.returncode == 3:
        print(
            "⚠ Could not reach OpenRouter catalog; using built-in defaults.",
            file=sys.stderr,
        )
        atomic_write_text(
            candidate_path,
            json.dumps(_fallback_candidates()) + "\n",
        )
        return 0
    if not verbose and result.stderr:
        sys.stderr.write(result.stderr)
    return result.returncode


def _guard_command(
    toolkit_dir: Path,
    project_root: Path,
    *,
    dry_run: bool,
) -> list[str]:
    command = [
        sys.executable,
        str(toolkit_dir / "guard-project.py"),
        "--project-root",
        str(project_root),
        "--config",
        str(project_root / "opencode.jsonc"),
    ]
    if dry_run:
        command.append("--dry-run")
    return command


def _guard_plan(
    toolkit_dir: Path,
    project_root: Path,
    *,
    verbose: bool,
) -> tuple[int, list[str]]:
    command = _guard_command(
        toolkit_dir,
        project_root,
        dry_run=True,
    )
    result = subprocess.run(command, text=True, capture_output=True, check=False)
    if result.returncode != 0:
        if result.stdout:
            sys.stderr.write(result.stdout)
        if result.stderr:
            sys.stderr.write(result.stderr)
        return result.returncode, []
    lines = result.stdout.splitlines()
    if verbose:
        lines += result.stderr.splitlines()
    return 0, ["   " + line for line in lines]


def _guard_apply(
    toolkit_dir: Path,
    project_root: Path,
    *,
    verbose: bool,
) -> int:
    command = _guard_command(
        toolkit_dir,
        project_root,
        dry_run=False,
    )
    if verbose:
        result = subprocess.run(command, text=True, check=False)
    else:
        result = subprocess.run(
            command,
            text=True,
            stdout=subprocess.DEVNULL,
            check=False,
        )
    return result.returncode


def _commands_plan(
    toolkit_dir: Path,
    target_dir: Path,
    specs: tuple[catalogs.CommandSpec, ...],
    *,
    verbose: bool,
    on_conflict: str = "backup",
) -> tuple[int, list[str]]:
    try:
        report = commands.install_commands(
            target_dir,
            specs=specs,
            dry_run=True,
            on_conflict=on_conflict,
            template_dir=toolkit_dir,
        )
    except (FileNotFoundError, commands.CommandInstallError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1, []
    commands.warn_report(report, on_conflict=on_conflict)
    lines = [
        f"[dry-run] Target directory: {report.target_dir}",
        *(
            f"[dry-run] Backup: {target} -> {backup}"
            for target, backup in report.backed_up
        ),
        *(
            f"[dry-run] Install: {toolkit_dir / target.name} -> {target} (644)"
            for target in report.installed
        ),
        *(f"[dry-run] Skip customized: {target}" for target in report.skipped),
    ]
    return 0, ["   " + line for line in lines]


def _commands_apply(
    toolkit_dir: Path,
    target_dir: Path,
    specs: tuple[catalogs.CommandSpec, ...],
    *,
    verbose: bool,
    on_conflict: str = "backup",
) -> int:
    try:
        report = commands.install_commands(
            target_dir,
            specs=specs,
            dry_run=False,
            on_conflict=on_conflict,
            template_dir=toolkit_dir,
        )
    except (FileNotFoundError, commands.CommandInstallError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    commands.warn_report(report, on_conflict=on_conflict)
    if verbose:
        for target, backup in report.backed_up:
            print(f"Backed up: {target} -> {backup}")
        for target in report.installed:
            print(f"Installed: {target}")
        for target in report.skipped:
            print(f"Preserved customized: {target}")
    return 0


def _commands_summary(specs: tuple[catalogs.CommandSpec, ...]) -> str:
    names = [f"/{spec.name}" for spec in specs]
    return " ".join(names)


def _read_candidate_models(candidate_file: Path) -> dict:
    try:
        payload = json.loads(candidate_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def run(options: Options) -> int:
    toolkit_dir = Path(
        options.toolkit_dir
        or os.environ.get("TOOLKIT_DIR")
        or catalogs.TOOLKIT_DIR
    ).expanduser().resolve()
    project_root = _resolve_project_root(options)
    if not project_root.is_dir():
        print(f"Error: project root not found: {project_root}", file=sys.stderr)
        return 1

    for required in ("recommend-models.py", "guard-project.py"):
        path = toolkit_dir / required
        if not path.is_file():
            print(f"Error: Missing required file: {path}", file=sys.stderr)
            return 1
    selected_specs = _selected_specs(options)
    try:
        commands.validate_templates(specs=selected_specs, template_dir=toolkit_dir)
    except FileNotFoundError as exc:
        print(f"Error: missing template file: {exc}", file=sys.stderr)
        return 1
    include_wiki_scaffold = options.install_practices and not options.no_wiki
    if include_wiki_scaffold:
        try:
            wiki.validate_scaffold_paths(project_root)
        except wiki.WikiScaffoldError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    with tempfile.TemporaryDirectory(prefix="vibe-setup-") as tmp:
        candidate_path = Path(tmp) / "candidate_models.json"
        code = resolve_models(
            toolkit_dir,
            candidate_path,
            recent=options.recent,
            no_zdr_ok=options.no_zdr_ok,
            verbose=options.verbose,
        )
        if code != 0:
            return code

        model_scope = "global" if options.global_models else "local"
        try:
            model_plan = prepare_model_setup(
                model_scope,
                project_root,
                candidate_path,
                profile_defaults=True,
            )
        except ModelSetupError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        print()
        print("PLAN:")
        print(SEPARATOR)
        print()
        print("1. Model choices:")
        for line in model_plan.dry_run_lines():
            print(f"   {line}")
        if model_plan.validation_detail == "valid":
            print("   Verified: candidate OpenCode config schema is valid.")

        print()
        print("2. Project guardrails (guard-project.py):")
        code, lines = _guard_plan(
            toolkit_dir,
            project_root,
            verbose=options.verbose,
        )
        if code != 0:
            return code
        for line in lines:
            print(line)

        commands_scope = "global" if options.global_commands else "local"
        commands_target = (
            commands.global_commands_dir()
            if options.global_commands
            else commands.project_commands_dir(project_root)
        )
        print()
        print(f"3. Slash commands ({commands_scope}):")
        on_conflict = "skip" if options.skip_customized else "backup"
        code, lines = _commands_plan(
            toolkit_dir,
            commands_target,
            selected_specs,
            verbose=options.verbose,
            on_conflict=on_conflict,
        )
        if code != 0:
            return code
        for line in lines:
            print(line)

        if include_wiki_scaffold:
            print()
            print("4. Wiki scaffold (wiki/):")
            scaffold_changes: list[str] = []
            try:
                wiki.scaffold_wiki(
                    project_root,
                    dry_run=True,
                    on_conflict=on_conflict,
                    changes=scaffold_changes,
                )
            except wiki.WikiScaffoldError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            if scaffold_changes:
                for change in scaffold_changes:
                    print(f"   [dry-run] {change}")
            else:
                print("   [dry-run] wiki scaffold unchanged")

        print()
        print(SEPARATOR)

        if options.dry_run:
            return 0

        if not options.yes_apply:
            print()
            sys.stdout.write("Apply these changes? [Y/n] ")
            sys.stdout.flush()
            reply = sys.stdin.read(1)
            print()
            if reply in ("N", "n"):
                return 2
            if reply == "":
                print(
                    "No interactive confirmation available; re-run with "
                    "--yes-apply to apply without a prompt.",
                    file=sys.stderr,
                )
                return 2

        print()
        print("Applying changes...")

        candidate_file = project_root / "candidate_models.json"
        atomic_write_text(
            candidate_file,
            candidate_path.read_text(encoding="utf-8"),
            mode=default_file_mode(),
        )
        try:
            model_lines = model_plan.apply()
        except (OSError, FileNotFoundError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if options.verbose:
            for line in model_lines:
                print(line)

        code = _guard_apply(
            toolkit_dir,
            project_root,
            verbose=options.verbose,
        )
        if code != 0:
            return code

        code = _commands_apply(
            toolkit_dir,
            commands_target,
            selected_specs,
            verbose=options.verbose,
            on_conflict=on_conflict,
        )
        if code != 0:
            return code

        if include_wiki_scaffold:
            try:
                wiki.scaffold_wiki(
                    project_root,
                    dry_run=False,
                    on_conflict=on_conflict,
                )
            except wiki.WikiScaffoldError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1

        if shutil.which("opencode"):
            try:
                config_text = (project_root / "opencode.jsonc").read_text(
                    encoding="utf-8"
                )
            except OSError as exc:
                print(f"Error: config validation failed: {exc}", file=sys.stderr)
                return 4
            ok, _ = validate_config_text(config_text)
            if not ok:
                print("Error: config validation failed.", file=sys.stderr)
                return 4
            validation_status = "OK"
        else:
            validation_status = "skipped (opencode CLI not found)"

        payload = _read_candidate_models(candidate_file)
        complex_model = payload.get("complex", "unknown")
        routine_model = payload.get("routine", "unknown")
        explore_model = payload.get("explore", "unknown")
        models_scope = "global" if options.global_models else "local"
        print()
        print(f"✓ Vibe setup complete: {project_root.name}")
        print(
            f"  Models ({models_scope}): complex={complex_model} · "
            f"routine={routine_model} · explore={explore_model}"
        )
        print("  Guardrails: .scratch/ · opencode.jsonc · docs/agent-policy.md")
        print(f"  Commands ({commands_scope}): {_commands_summary(selected_specs)}")
        print(f"  Config validated: {validation_status}")
        print()
        print("Next:")
        print(f"  cd {project_root} && opencode      # press Tab to choose complex or routine")
        print(f"  Quickstart: {_quickstart_reference(toolkit_dir)}")
        print()
        return 0


def main(argv: list[str] | None = None) -> int:
    try:
        options = parse_args(list(sys.argv[1:] if argv is None else argv))
    except SystemExit as exc:
        return int(exc.code or 0)
    if options is None:
        return 0
    return run(options)


if __name__ == "__main__":
    raise SystemExit(main())
