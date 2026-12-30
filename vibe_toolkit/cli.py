"""Additive `vibe` CLI dispatcher (2.2.0 bridge)."""

from __future__ import annotations

import os
import runpy
import subprocess
import sys
from pathlib import Path

from . import commands, model_choices, search, version, wiki_checks

TOOLKIT_ROOT = Path(__file__).resolve().parents[1]
if str(TOOLKIT_ROOT) not in sys.path:
    sys.path.insert(0, str(TOOLKIT_ROOT))

USAGE = """Usage: vibe <command> [options]

Additive bridge CLI; existing commands remain unchanged until v3.0.0.

Commands:
  setup                         One-command project setup
  guard [options]               Project guardrails and policy setup
  models show|install|recommend|search
                                Model setup, recommendation, and ZDR search
  commands [options]            Install slash commands from the catalog
  audit compare|compute         Session cost and compute-time telemetry
  wiki-check [options]          Validate the project wiki
  version [options]             Show toolkit and OpenCode versions

Run `vibe <command> --help` for command-specific options.
"""


def _exit_code(exc: SystemExit) -> int:
    code = exc.code
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    if code:
        print(code, file=sys.stderr)
    return 1


def _invoke(function, argv: list[str]) -> int:
    try:
        result = function(argv)
    except SystemExit as exc:
        return _exit_code(exc)
    return result if isinstance(result, int) else 0


def _run_script(script_name: str, argv: list[str]) -> int:
    path = TOOLKIT_ROOT / script_name
    old_argv = sys.argv
    sys.argv = [str(path), *argv]
    try:
        runpy.run_path(str(path), run_name="__main__")
    except SystemExit as exc:
        return _exit_code(exc)
    finally:
        sys.argv = old_argv
    return 0


def _run_setup(argv: list[str]) -> int:
    env = os.environ.copy()
    root = str(TOOLKIT_ROOT)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = f"{root}{os.pathsep}{existing}" if existing else root
    result = subprocess.run(
        [sys.executable, "-m", "vibe_toolkit.setup", *argv],
        env=env,
        check=False,
    )
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(USAGE, end="")
        return 0
    if args[0] == "--version":
        print(f"vibe-toolkit {version.TOOLKIT_VERSION}")
        return 0

    command, rest = args[0], args[1:]
    if command == "setup":
        return _run_setup(rest)
    if command == "guard":
        return _run_script("guard-project.py", rest)
    if command == "models":
        if not rest:
            print(USAGE, end="", file=sys.stderr)
            return 2
        sub, sub_args = rest[0], rest[1:]
        if sub == "show":
            return _run_script("show-model-setup.py", sub_args)
        if sub == "install":
            return _invoke(
                lambda values: model_choices.main(
                    values, command="vibe models install"
                ),
                sub_args,
            )
        if sub == "recommend":
            return _run_script("recommend-models.py", sub_args)
        if sub == "search":
            return _invoke(search.main, sub_args)
        print(f"Unknown models command: {sub}", file=sys.stderr)
        return 2
    if command == "commands":
        return _invoke(commands.main, rest)
    if command == "audit":
        if not rest:
            print(USAGE, end="", file=sys.stderr)
            return 2
        sub, sub_args = rest[0], rest[1:]
        if sub == "compare":
            return _run_script("compare_opencode_runs.py", sub_args)
        if sub == "compute":
            return _run_script("active_compute_time.py", sub_args)
        print(f"Unknown audit command: {sub}", file=sys.stderr)
        return 2
    if command == "wiki-check":
        return _invoke(wiki_checks.main, rest)
    if command == "version":
        return _invoke(version.main, rest)
    print(f"Unknown command: {command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
