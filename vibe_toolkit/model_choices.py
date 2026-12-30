"""Wrapper argument handling for model-choice installers."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from . import models
from .version import summary

LOCAL_USAGE = """Usage: {command} [OPTIONS]

Install or merge OpenCode model choices. Defaults to the project-local
<project-root>/opencode.jsonc. Use --global for ~/.config/opencode/opencode.jsonc.

Options:
  --local                  Target the project config (default)
  --global                 Target the global config
  --project-root <path>    Project root (default: git top-level or cwd)
  -n, --dry-run            Show planned changes without modifying files
  --overwrite              Overwrite model-owned keys, preserving other config keys
  --strict                 Fail if template values would override existing values
  --with-profile-defaults  Add compaction defaults and disable the build agent
  --models-file <path>     JSON with "complex", "routine", optional "explore"
  --version                Show toolkit and OpenCode versions
  -h, --help               Show this help

--config is not supported; use --local/--global and --project-root.
"""


def _resolve_local_project_root(raw_project_root: str) -> tuple[Path | None, str | None]:
    if raw_project_root:
        requested = raw_project_root
        try:
            root = Path(requested).expanduser().resolve()
            if not root.is_dir():
                return None, requested
            return root, None
        except OSError:
            return None, requested
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0 and result.stdout.strip():
        return Path(result.stdout.strip()), None
    return Path.cwd(), None


def _run_setup(
    *,
    scope: str,
    project_root: str,
    models_file: str,
    dry_run: bool,
    overwrite: bool,
    strict: bool,
    profile_defaults: bool,
) -> int:
    if models_file and not Path(models_file).is_file():
        print(f"Error: --models-file '{models_file}' not found.", file=sys.stderr)
        return 1

    args = ["setup"]
    if scope == "local":
        resolved, error_root = _resolve_local_project_root(project_root)
        if resolved is None:
            print(f"Error: --project-root '{error_root}' not found.", file=sys.stderr)
            return 1
        args.extend(["--scope", "local", "--project-root", str(resolved)])
    else:
        args.extend(["--scope", "global"])

    if dry_run:
        args.append("--dry-run")
    if overwrite:
        args.append("--overwrite")
    if strict:
        args.append("--strict")
    if profile_defaults:
        args.append("--profile-defaults")
    if models_file:
        args.extend(["--models-file", models_file])
    return models.main(args)


def _run_local(argv: list[str], command: str) -> int:
    scope = "local"
    project_root = ""
    models_file = ""
    dry_run = False
    overwrite = False
    strict = False
    profile_defaults = False
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--local":
            scope = "local"
        elif arg == "--global":
            scope = "global"
        elif arg in ("-n", "--dry-run"):
            dry_run = True
        elif arg == "--overwrite":
            overwrite = True
        elif arg == "--strict":
            strict = True
        elif arg == "--with-profile-defaults":
            profile_defaults = True
        elif arg in ("--models-file", "--project-root"):
            if index + 1 >= len(argv):
                print(f"Error: {arg} requires a value.", file=sys.stderr)
                return 1
            value = argv[index + 1]
            index += 1
            if arg == "--models-file":
                models_file = value
            else:
                project_root = value
        elif arg.startswith("--models-file="):
            models_file = arg.split("=", 1)[1]
        elif arg.startswith("--project-root="):
            project_root = arg.split("=", 1)[1]
        elif arg == "--config" or arg.startswith("--config="):
            print(
                f"Error: --config is not supported by {command}; use --local/--global and --project-root.",
                file=sys.stderr,
            )
            return 1
        elif arg in ("-h", "--help"):
            print(LOCAL_USAGE.format(command=command), end="")
            return 0
        elif arg == "--version":
            print(summary())
            return 0
        else:
            print(f"Unknown option: {arg}", file=sys.stderr)
            print(LOCAL_USAGE.format(command=command), end="", file=sys.stderr)
            return 1
        index += 1
    return _run_setup(
        scope=scope,
        project_root=project_root,
        models_file=models_file,
        dry_run=dry_run,
        overwrite=overwrite,
        strict=strict,
        profile_defaults=profile_defaults,
    )


def main(
    argv: list[str] | None = None,
    *,
    command: str = "setup-model-choices.sh",
) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    return _run_local(args, command)


if __name__ == "__main__":
    raise SystemExit(main())
