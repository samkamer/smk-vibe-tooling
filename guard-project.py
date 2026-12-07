#!/usr/bin/env python3
"""
Initialize or refresh a project for safe agent work.

Re-runnable at any time: creates a single gitignored `.scratch/` workspace,
merges an OpenCode permission policy into the project config (V1 `permission`
now, V2 `permissions` when the installed CLI supports it), and writes an agent
policy document. Command templates are installed only with `--install-commands`.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
POLICY_VERSION = 1
SCRATCH_SUBDIRS = ("tmp", "cache", "toolchains", "logs")
GITIGNORE_ENTRY = "/.scratch/"
COMMAND_FILES = ("handoff.md", "resume.md", "handoff-auto.md", "resume-auto.md", "guard-project.md")

V1_PERMISSION = {
    "external_directory": "ask",
    "read": {
        "$HOME/.ssh/*": "deny",
        "$HOME/.aws/*": "deny",
        "$HOME/.gnupg/*": "deny",
    },
    "bash": {
        "sudo *": "deny",
    },
    "task": {"*": "ask", "explore": "allow", "general": "deny"},
}

V2_PERMISSIONS = [
    {"action": "external_directory", "resource": "*", "effect": "ask"},
    {"action": "read", "resource": "$HOME/.ssh/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.aws/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.gnupg/*", "effect": "deny"},
    {"action": "shell", "resource": "sudo *", "effect": "deny"},
    {"action": "subagent", "resource": "*", "effect": "ask"},
    {"action": "subagent", "resource": "explore", "effect": "allow"},
    {"action": "subagent", "resource": "general", "effect": "deny"},
]

POLICY_DOC = """# Agent Access & Environment Policy

policy_version: {policy_version}

## Workspace boundary
- Treat the project root as the trust boundary. Do not read, write, or execute
  against paths outside it without explicit user approval.
- Before any external access, state the absolute path/command, read vs write,
  why the workspace cannot satisfy it, the scope/duration, and the local
  alternative you rejected. Only then request approval.
- Never access `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.config`, `~/.local/share`,
  other repositories, `/etc`, or `/var` without approval (secrets stay denied).

## Scratch and caches
- Use only `.scratch/tmp`, `.scratch/cache`, `.scratch/toolchains`, and
  `.scratch/logs` for disposable files, caches, and local toolchains.
- Redirect tool caches into `.scratch/cache` where possible, e.g.
  `XDG_CACHE_HOME`, `PIP_CACHE_DIR`, `UV_CACHE_DIR`, `NPM_CONFIG_CACHE`,
  `CARGO_HOME`, `GOMODCACHE`, `MISE_DATA_DIR`.
- Do not commit `.scratch/` contents.

## System tools and toolchains
- Read/execute system-installed tools needed for build, test, and lint
  (for example `python3`, `node`, `git`, `rg`, `make`, compilers).
- Do not install packages globally, run `sudo`, modify shell startup files, or
  edit the global OpenCode configuration without explicit approval.
- Prefer project-local pinned toolchains under `.scratch/toolchains` only when
  version compatibility requires it.

## Sub-agents
- Sub-agents inherit these constraints; do not delegate an external-access
  decision to a sub-agent.
- Keep `explore` read-only. Do not let sub-agents edit or launch further
  sub-agents without approval.
"""


def strip_jsonc(text: str) -> str:
    pattern = re.compile(r'("(?:\\.|[^"\\])*")|//[^\r\n]*|/\*[\s\S]*?\*/', re.MULTILINE)
    no_comments = pattern.sub(lambda m: m.group(1) if m.group(1) else "", text)
    return re.sub(r",(\s*[}\]])", r"\1", no_comments)


def merge_dict(base: dict, overlay: dict) -> dict:
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = merge_dict(merged[key], value)
        else:
            merged[key] = value
    return merged


def isolated_env(home: Path) -> dict:
    env = os.environ.copy()
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
    })
    return env


def validate_config_text(config_text: str) -> tuple[bool, str]:
    """Validate JSONC with the installed opencode CLI. Missing CLI is not fatal."""
    opencode = shutil.which("opencode")
    if not opencode:
        return True, "opencode CLI unavailable; skipped validation"
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        config_dir = home / ".config" / "opencode"
        config_dir.mkdir(parents=True)
        (config_dir / "opencode.jsonc").write_text(config_text, encoding="utf-8")
        result = subprocess.run(
            [opencode, "debug", "config", "--pure"],
            env=isolated_env(home),
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            return False, detail
    return True, "valid"


def detect_permission_format() -> str:
    """Return 'v2' when the CLI accepts the ordered permissions ruleset, else 'v1'."""
    if not shutil.which("opencode"):
        return "v1"
    probe = json.dumps(
        {
            "$schema": "https://opencode.ai/config.json",
            "permissions": [
                {"action": "external_directory", "resource": "*", "effect": "ask"}
            ],
        },
        indent=2,
    )
    ok, detail = validate_config_text(probe + "\n")
    if ok:
        return "v2"
    if "V2 permissions" in detail and "not supported" in detail:
        return "v1"
    print(f"Warning: could not probe permission format ({detail}); defaulting to v1.", file=sys.stderr)
    return "v1"


def apply_policy(cfg: dict, permission_format: str) -> dict:
    out = dict(cfg)
    if permission_format == "v2":
        existing = out.get("permissions")
        rules = list(existing) if isinstance(existing, list) else []
        missing = [dict(rule) for rule in V2_PERMISSIONS if rule not in rules]
        out["permissions"] = rules + missing
    else:
        existing = out.get("permission")
        base = existing if isinstance(existing, dict) else {}
        out["permission"] = merge_dict(base, V1_PERMISSION)
    return out


def ensure_scratch(root: Path, dry_run: bool, changes: list[str]) -> None:
    for name in SCRATCH_SUBDIRS:
        target = root / ".scratch" / name
        if target.is_dir():
            continue
        changes.append(f"mkdir {target}")
        if not dry_run:
            target.mkdir(parents=True, exist_ok=True)
            (target / ".gitignore").write_text("*\n!.gitignore\n", encoding="utf-8")


def update_gitignore(root: Path, dry_run: bool, changes: list[str]) -> None:
    path = root / ".gitignore"
    existing = path.read_text(encoding="utf-8") if path.exists() else ""
    if any(line.strip() == GITIGNORE_ENTRY for line in existing.splitlines()):
        return
    changes.append(f"append {GITIGNORE_ENTRY} to {path}")
    if dry_run:
        return
    prefix = "" if not existing or existing.endswith("\n") else "\n"
    path.write_text(existing + prefix + GITIGNORE_ENTRY + "\n", encoding="utf-8")


def write_policy_doc(root: Path, dry_run: bool, changes: list[str]) -> None:
    path = root / "docs" / "agent-policy.md"
    content = POLICY_DOC.format(policy_version=POLICY_VERSION)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return
    changes.append(f"write {path}")
    if not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def write_config(
    config_path: Path,
    permission_format: str,
    dry_run: bool,
    changes: list[str],
) -> bool:
    existing_cfg = {}
    original_text = ""
    if config_path.exists():
        original_text = config_path.read_text(encoding="utf-8")
        try:
            existing_cfg = json.loads(strip_jsonc(original_text))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Error parsing existing config {config_path}: {exc}", file=sys.stderr)
            return False

    cfg = existing_cfg if isinstance(existing_cfg, dict) else {}
    cfg.setdefault("$schema", "https://opencode.ai/config.json")
    cfg = apply_policy(cfg, permission_format)
    new_text = json.dumps(cfg, indent=2) + "\n"

    if existing_cfg == cfg:
        changes.append(f"unchanged {config_path}")
        return True

    ok, detail = validate_config_text(new_text)
    if not ok:
        print(f"Error: candidate config failed OpenCode validation: {detail}", file=sys.stderr)
        return False

    changes.append(f"write {config_path} ({permission_format} permissions)")
    if dry_run:
        return True

    if config_path.exists():
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = config_path.with_name(f"{config_path.name}.{timestamp}.bak")
        n = 1
        while backup.exists():
            backup = config_path.with_name(f"{config_path.name}.{timestamp}.{n}.bak")
            n += 1
        shutil.copy2(config_path, backup)
        backup.write_text(original_text, encoding="utf-8")
        changes.append(f"backup {config_path} -> {backup}")

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(new_text, encoding="utf-8")
    return True


def install_commands(root: Path, dry_run: bool, changes: list[str]) -> None:
    target_dir = root / ".opencode" / "commands"
    backup_dir = target_dir / "backups"
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    for name in COMMAND_FILES:
        source = SCRIPT_DIR / name
        if not source.is_file():
            print(f"Warning: missing command template {source}", file=sys.stderr)
            continue

        content = source.read_bytes()

        target = target_dir / name
        if target.is_file() and target.read_bytes() == content:
            continue
        changes.append(f"install {target}")
        if dry_run:
            continue

        target_dir.mkdir(parents=True, exist_ok=True)
        if target.exists():
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{name}.{timestamp}.bak"
            n = 1
            while backup.exists():
                backup = backup_dir / f"{name}.{timestamp}.{n}.bak"
                n += 1
            shutil.copy2(target, backup)
        target.write_bytes(content)
        target.chmod(0o644)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Initialize or refresh project directories, OpenCode permissions, and agent policy."
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=Path.cwd(),
        help="Project root to initialize (default: current directory).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Project OpenCode config (default: <root>/opencode.jsonc).",
    )
    parser.add_argument(
        "--permission-format",
        choices=("auto", "v1", "v2"),
        default="auto",
        help="OpenCode permission schema to emit (default: auto-detect).",
    )
    parser.add_argument(
        "--install-commands",
        action="store_true",
        help="Also install/update the handoff, resume, and guard-project command files.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned changes without writing anything.",
    )
    args = parser.parse_args()

    root = args.project_root.expanduser().resolve()
    if not root.is_dir():
        print(f"Error: project root not found: {root}", file=sys.stderr)
        return 1

    config_path = args.config or (root / "opencode.jsonc")
    permission_format = (
        detect_permission_format()
        if args.permission_format == "auto"
        else args.permission_format
    )

    changes: list[str] = []
    ensure_scratch(root, args.dry_run, changes)
    update_gitignore(root, args.dry_run, changes)
    write_policy_doc(root, args.dry_run, changes)
    if not write_config(config_path, permission_format, args.dry_run, changes):
        return 1
    if args.install_commands:
        install_commands(root, args.dry_run, changes)

    prefix = "[dry-run] " if args.dry_run else ""
    print(f"{prefix}Initialized or refreshed {root} (permission format: {permission_format}, policy_version: {POLICY_VERSION})")
    for change in changes:
        print(f"{prefix}- {change}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
