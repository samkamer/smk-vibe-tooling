"""JSONC parsing, config resolve/validate, and the sole owner of ``debug config``."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

try:
    from .version import TOOLKIT_VERSION, detect_opencode
except ImportError:
    from vibe_toolkit.version import TOOLKIT_VERSION, detect_opencode


def strip_jsonc(text: str) -> str:
    """Remove // line comments, /* block comments */, and trailing commas."""
    pattern = re.compile(
        r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*[\s\S]*?\*/',
        re.MULTILINE,
    )
    no_comments = pattern.sub(
        lambda m: m.group(1) if m.group(1) is not None else "", text
    )
    string_pattern = re.compile(r'"(?:\\.|[^"\\])*"')
    out: list[str] = []
    last = 0
    for match in string_pattern.finditer(no_comments):
        out.append(
            re.sub(r",(\s*[}\]])", r"\1", no_comments[last : match.start()])
        )
        out.append(match.group(0))
        last = match.end()
    out.append(re.sub(r",(\s*[}\]])", r"\1", no_comments[last:]))
    return "".join(out)


def parse_jsonc(text: str) -> Any:
    """Parse JSONC text, raising ``json.JSONDecodeError`` on malformed input."""
    return json.loads(strip_jsonc(text))


def parse_config(text: str) -> dict:
    """Parse a config document and require a JSON object root."""
    data = parse_jsonc(text)
    if not isinstance(data, dict):
        raise ValueError("config root must be a JSON object")
    return data


def deep_merge(base: dict, overlay: dict) -> dict:
    """Recursively merge overlay into base; overlay values take precedence."""
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def merge_config(base: dict, overlay: dict, path: str = "$") -> tuple[dict, list[str], list[str]]:
    """Merge configs reporting incompatible types and overridden paths."""
    conflicts: list[str] = []
    overrides: list[str] = []

    def merge(base_value: Any, overlay_value: Any, current: str) -> tuple[Any, list[str], list[str]]:
        if isinstance(base_value, dict) and isinstance(overlay_value, dict):
            merged = dict(base_value)
            for key, value in overlay_value.items():
                child = f"{current}.{key}" if current != "$" else f"$.{key}"
                if key in merged:
                    merged[key] = merge(merged[key], value, child)[0]
                else:
                    merged[key] = value
            return merged, conflicts, overrides

        if isinstance(base_value, list) and isinstance(overlay_value, list):
            if base_value != overlay_value:
                overrides.append(current)
            return overlay_value, conflicts, overrides

        if isinstance(base_value, dict) != isinstance(overlay_value, dict) or (
            isinstance(base_value, list) != isinstance(overlay_value, list)
        ):
            conflicts.append(current)
            return base_value, conflicts, overrides

        if base_value != overlay_value:
            overrides.append(current)
        return overlay_value, conflicts, overrides

    merged, conflicts, overrides = merge(base, overlay, path)
    return merged, conflicts, overrides


def home_base() -> Path:
    """Get the user's home directory, respecting snap confinement."""
    snap_home = os.environ.get("SNAP_REAL_HOME")
    return Path(snap_home) if snap_home else Path.home()


def config_home() -> Path:
    """Get the XDG config root, respecting snap confinement (snap wins)."""
    snap_home = os.environ.get("SNAP_REAL_HOME")
    if snap_home:
        return Path(snap_home) / ".config"
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    return home_base() / ".config"


def get_opencode_home() -> Path:
    """Return the snap/XDG-aware OpenCode data directory."""
    return home_base() / ".local" / "share" / "opencode"


def get_opencode_config_home() -> Path:
    """Return the snap/XDG-aware OpenCode configuration directory."""
    return config_home() / "opencode"


def find_config_file(directory: Path) -> Path | None:
    """Find opencode.jsonc or opencode.json in a directory (.jsonc wins)."""
    for name in ("opencode.jsonc", "opencode.json"):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def load_config(path: Path | None) -> dict | None:
    """Load a JSONC config document; return None when the path is absent."""
    if not path or not path.is_file():
        return None
    return parse_config(path.read_text(encoding="utf-8"))


def global_config_path() -> Path | None:
    """Find the global OpenCode config file using snap/XDG-aware paths."""
    return find_config_file(config_home() / "opencode")


def isolated_env(home: Path) -> dict[str, str]:
    """Environment with HOME, XDG dirs, and SNAP_REAL_HOME isolated to ``home``."""
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_DATA_HOME": str(home / ".local" / "share"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "XDG_STATE_HOME": str(home / ".local" / "state"),
            "SNAP_REAL_HOME": str(home),
        }
    )
    return env


def _run_debug_config(
    binary: str, config_text: str, extra_args: list[str]
) -> tuple[int, str, str]:
    with tempfile.TemporaryDirectory(prefix="vibe-toolkit-") as tmp:
        home = Path(tmp)
        project = home / "project"
        project.mkdir()
        config_dir = home / ".config" / "opencode"
        config_dir.mkdir(parents=True)
        (config_dir / "opencode.jsonc").write_text(config_text, encoding="utf-8")
        result = subprocess.run(
            [binary, "debug", "config", *extra_args],
            cwd=project,
            env=isolated_env(home),
            text=True,
            capture_output=True,
            check=False,
            timeout=60,
        )
        return result.returncode, result.stdout or "", result.stderr or ""


def validate_config_text(config_text: str) -> tuple[bool, str]:
    """Validate JSONC with the installed opencode CLI. Missing CLI is not fatal."""
    try:
        parse_config(config_text)
    except json.JSONDecodeError as exc:
        return False, f"invalid JSONC: {exc}"
    except ValueError as exc:
        return False, str(exc)

    info = detect_opencode()
    if not info.available:
        return True, "opencode CLI unavailable; skipped validation"

    args = ["--standalone"] if info.major == 2 else ["--pure"]
    try:
        returncode, stdout, stderr = _run_debug_config(info.binary, config_text, args)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if returncode != 0:
        return False, (stderr or stdout).strip()
    return True, "valid"


def resolve_config_text(config_text: str) -> tuple[dict | None, str]:
    """Resolve config via the installed CLI in an isolated HOME and empty cwd."""
    info = detect_opencode()
    if not info.available:
        return None, "opencode CLI unavailable"

    args = ["--standalone"] if info.major == 2 else ["--pure"]
    try:
        returncode, stdout, stderr = _run_debug_config(info.binary, config_text, args)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, str(exc)
    if returncode != 0:
        return None, (stderr or stdout).strip()

    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return None, f"could not parse resolved config: {exc}"

    if info.major == 2:
        if not isinstance(payload, list):
            return None, "unexpected OpenCode v2 config source payload"
        resolved: dict = {}
        found = False
        for source in payload:
            if isinstance(source, dict) and isinstance(source.get("info"), dict):
                resolved = deep_merge(resolved, source["info"])
                found = True
        if not found:
            return None, "OpenCode v2 config sources contained no document"
        return resolved, ""

    if not isinstance(payload, dict):
        return None, "resolved config root is not a JSON object"
    return payload, ""


def detect_permission_format() -> str:
    """Return ``v2`` for OpenCode v2, ``v1`` for v1 (warn on unknown majors)."""
    info = detect_opencode()
    if info.major == 2:
        return "v2"
    if info.major == 1:
        return "v1"
    if info.available:
        if info.major is None:
            print(
                "Warning: could not determine OpenCode major version; defaulting to v1 permission schema.",
                file=sys.stderr,
            )
        else:
            print(
                f"Warning: unsupported OpenCode major version {info.major}; defaulting to v2 permission schema.",
                file=sys.stderr,
            )
            return "v2"
    return "v1"


def _cmd_validate(args: argparse.Namespace) -> int:
    try:
        text = Path(args.file).read_text(encoding="utf-8")
    except OSError as exc:
        print(f"error: cannot read {args.file}: {exc}", file=sys.stderr)
        return 1
    ok, detail = validate_config_text(text)
    if not ok:
        print(detail, file=sys.stderr)
        return 1
    print(detail)
    return 0


def _cmd_merge(args: argparse.Namespace) -> int:
    existing_path = Path(args.existing)
    template_path = Path(args.template)
    try:
        base_cfg = parse_jsonc(existing_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"Error parsing existing config {existing_path}: {exc}", file=sys.stderr)
        return 1
    if not isinstance(base_cfg, dict):
        print(f"Error: existing config {existing_path} root must be a JSON object.", file=sys.stderr)
        return 1
    overlay_cfg = parse_config(template_path.read_text(encoding="utf-8"))
    merged_cfg, conflicts, overrides = merge_config(base_cfg, overlay_cfg)
    if conflicts:
        print("Error: cannot merge incompatible values at: " + ", ".join(conflicts), file=sys.stderr)
        return 1
    if args.strict and overrides:
        print("Error: template differs from existing values at: " + ", ".join(overrides), file=sys.stderr)
        return 1
    if overrides:
        print("Template will override existing values at: " + ", ".join(overrides))
    Path(args.out).write_text(json.dumps(merged_cfg, indent=2) + "\n", encoding="utf-8")
    return 0


def _cmd_overlay(args: argparse.Namespace) -> int:
    existing_path = Path(args.existing)
    template_path = Path(args.template)
    overlay_cfg = parse_config(template_path.read_text(encoding="utf-8"))
    try:
        existing_text = existing_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        base_cfg = {}
    except OSError as exc:
        print(f"Error reading existing config {existing_path}: {exc}", file=sys.stderr)
        return 1
    else:
        try:
            base_cfg = parse_config(existing_text)
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"Error parsing existing config {existing_path}: {exc}", file=sys.stderr)
            return 1
    Path(args.out).write_text(
        json.dumps(deep_merge(base_cfg, overlay_cfg), indent=2) + "\n",
        encoding="utf-8",
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Shared OpenCode config I/O helpers.")
    parser.add_argument(
        "--version",
        action="version",
        version=f"vibe-toolkit {TOOLKIT_VERSION}",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("detect-format", help="Print v1 or v2 for the installed OpenCode.")

    validate_parser = sub.add_parser("validate", help="Validate a config file.")
    validate_parser.add_argument("file")

    merge_parser = sub.add_parser("merge", help="Merge template into existing config.")
    merge_parser.add_argument("existing")
    merge_parser.add_argument("template")
    merge_parser.add_argument("out")
    merge_parser.add_argument("--strict", action="store_true")

    overlay_parser = sub.add_parser(
        "overlay", help="Overlay template on existing config, preserving unknown keys."
    )
    overlay_parser.add_argument("existing")
    overlay_parser.add_argument("template")
    overlay_parser.add_argument("out")

    args = parser.parse_args(argv)
    if args.command == "detect-format":
        print(detect_permission_format())
        return 0
    if args.command == "validate":
        return _cmd_validate(args)
    if args.command == "merge":
        return _cmd_merge(args)
    if args.command == "overlay":
        return _cmd_overlay(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
