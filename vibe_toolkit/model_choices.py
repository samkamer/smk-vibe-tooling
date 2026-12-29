"""Wrapper argument handling for model-choice installers."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from . import models
from .version import summary

LOCAL_USAGE = """Usage: setup-model-choices.sh [OPTIONS]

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

--config is not supported by this wrapper. Invoke the deprecated
setup-global-model-choices.sh directly if you need a custom target path.
"""

GLOBAL_USAGE = """DEPRECATED:
  setup-global-model-choices.sh is deprecated and will be removed in a future
  release. Use setup-model-choices.sh instead (defaults to local project scope).

Usage: setup-global-model-choices.sh [OPTIONS]

Install or merge OpenCode model choices into a configuration file.
Default target: ~/.config/opencode/opencode.jsonc (global).
With --config, target a project-local or custom path.

Options:
  --local                  Target project-local opencode.jsonc (default: <project-root>/opencode.jsonc)
  --global                 Target global config (default: ~/.config/opencode/opencode.jsonc)
  --project-root <path>    Project root directory (default: git top-level or cwd)
  -n, --dry-run            Validate and show planned changes without modifying files
  --config <path>          Target configuration file (deprecated; use --local/--global instead).
                           If provided, overrides --local/--global.
  --overwrite              Overwrite model-owned keys, preserving other config keys
  --strict                 Fail if template values would override different existing values
  --with-profile-defaults  Add compaction defaults and disable the build agent
  --models-file <path>     JSON file with "complex" and "routine" model IDs to substitute
                           into the template (e.g. candidate_models.json from recommend-models.py).
                           Optional "explore" key overrides small_model and the explore sub-agent.
  --version                Show toolkit and OpenCode versions
  -h, --help               Show this help message
"""

GENERAL_USAGE = """Usage: python3 -m vibe_toolkit.model_choices local|legacy [OPTIONS]

Run the project-local or deprecated global model-choices wrapper.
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
    config_path: str,
    models_file: str,
    dry_run: bool,
    overwrite: bool,
    strict: bool,
    profile_defaults: bool,
    from_local_wrapper: bool = False,
) -> int:
    if not from_local_wrapper and os.environ.get("SETUP_MODEL_CHOICES_FROM_WRAPPER", "0") != "1":
        print(
            "Warning: setup-global-model-choices.sh is deprecated; use setup-model-choices.sh instead.",
            file=sys.stderr,
        )

    if models_file and not Path(models_file).is_file():
        print(f"Error: --models-file '{models_file}' not found.", file=sys.stderr)
        return 1

    args = ["setup"]
    if config_path:
        args.extend(["--config", config_path])
    elif scope == "local":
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


def _run_local(argv: list[str]) -> int:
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
                "Error: --config is not supported by setup-model-choices.sh; use --local/--global and --project-root.",
                file=sys.stderr,
            )
            return 1
        elif arg in ("-h", "--help"):
            print(LOCAL_USAGE, end="")
            return 0
        elif arg == "--version":
            print(summary())
            return 0
        else:
            print(f"Unknown option: {arg}", file=sys.stderr)
            print(LOCAL_USAGE, end="", file=sys.stderr)
            return 1
        index += 1
    return _run_setup(
        scope=scope,
        project_root=project_root,
        config_path="",
        models_file=models_file,
        dry_run=dry_run,
        overwrite=overwrite,
        strict=strict,
        profile_defaults=profile_defaults,
        from_local_wrapper=True,
    )


def _run_legacy(argv: list[str]) -> int:
    dry_run = False
    overwrite = False
    strict = False
    profile_defaults = False
    models_file = ""
    config_path = ""
    scope = ""
    project_root = ""
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg in ("-n", "--dry-run"):
            dry_run = True
        elif arg == "--overwrite":
            overwrite = True
        elif arg == "--strict":
            strict = True
        elif arg == "--with-profile-defaults":
            profile_defaults = True
        elif arg == "--local":
            scope = "local"
        elif arg == "--global":
            scope = "global"
        elif arg in ("--project-root", "--config", "--models-file"):
            if index + 1 >= len(argv):
                print(f"Error: {arg} requires a value.", file=sys.stderr)
                print(GLOBAL_USAGE, end="", file=sys.stderr)
                return 1
            value = argv[index + 1]
            index += 1
            if arg == "--project-root":
                project_root = value
            elif arg == "--config":
                config_path = value
            else:
                models_file = value
        elif arg in ("-h", "--help"):
            print(GLOBAL_USAGE, end="")
            return 0
        elif arg == "--version":
            print(summary())
            return 0
        else:
            print(f"Unknown option: {arg}", file=sys.stderr)
            print(GLOBAL_USAGE, end="", file=sys.stderr)
            return 1
        index += 1
    return _run_setup(
        scope=scope or "global",
        project_root=project_root,
        config_path=config_path,
        models_file=models_file,
        dry_run=dry_run,
        overwrite=overwrite,
        strict=strict,
        profile_defaults=profile_defaults,
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print(GENERAL_USAGE, end="", file=sys.stderr)
        return 2
    if args[0] == "local":
        return _run_local(args[1:])
    if args[0] == "legacy":
        return _run_legacy(args[1:])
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
