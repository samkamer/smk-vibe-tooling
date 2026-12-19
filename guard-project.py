#!/usr/bin/env python3
"""
Initialize or refresh a project for safe agent work.

Re-runnable at any time: creates a single gitignored `.scratch/` workspace,
merges an OpenCode permission policy into the project config (V1 `permission`
now, V2 `permissions` when the installed CLI supports it), references the agent
policy via `instructions`, and semantically verifies the written config. Command
templates are installed only with `--install-commands`.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

try:
    from vibe_toolkit.catalogs import select_commands
    from vibe_toolkit.commands import CommandInstallError, install_project_commands
    from vibe_toolkit.config_io import (
        detect_permission_format,
        global_config_path,
        load_config,
        parse_jsonc,
        resolve_config_text,
        validate_config_text,
    )
    from vibe_toolkit.fsutil import next_backup_path
    from vibe_toolkit.guard import (
        # _last_rule_effect/_perm_effect re-exported for compatibility.
        _last_rule_effect,
        _perm_effect,
        apply_policy,
        semantic_problems,
    )
    from vibe_toolkit.version import TOOLKIT_VERSION
    from vibe_toolkit.wiki import (
        WikiScaffoldError,
        scaffold_wiki,
        validate_scaffold_paths,
    )
except ModuleNotFoundError:  # loaded via importlib without the repo root on sys.path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from vibe_toolkit.catalogs import select_commands
    from vibe_toolkit.commands import CommandInstallError, install_project_commands
    from vibe_toolkit.config_io import (
        detect_permission_format,
        global_config_path,
        load_config,
        parse_jsonc,
        resolve_config_text,
        validate_config_text,
    )
    from vibe_toolkit.fsutil import next_backup_path
    from vibe_toolkit.guard import (
        # _last_rule_effect/_perm_effect re-exported for compatibility.
        _last_rule_effect,
        _perm_effect,
        apply_policy,
        semantic_problems,
    )
    from vibe_toolkit.version import TOOLKIT_VERSION
    from vibe_toolkit.wiki import (
        WikiScaffoldError,
        scaffold_wiki,
        validate_scaffold_paths,
    )

SCRIPT_DIR = Path(__file__).resolve().parent
POLICY_VERSION = 2
SCRATCH_SUBDIRS = ("tmp", "cache", "toolchains", "logs")
GITIGNORE_ENTRY = "/.scratch/"

POLICY_DOC = """# Agent Access & Environment Policy

policy_version: {policy_version}

This policy is loaded through the project's `instructions` setting.

## Workspace boundary
- Treat the project root as the trust boundary. Do not read, write, or execute
  against paths outside it without explicit user approval.
- Before any external access, state the absolute path/command, read vs write,
  why the workspace cannot satisfy it, the scope/duration, and the local
  alternative you rejected. Only then request approval.
- OpenCode enforces the boundary: V1 sets `external_directory: ask`; V2 denies
  outside access and re-allows only the toolkit directory and the live
  `~/.local/share/opencode/opencode.db*` database.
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
- Do not install packages globally, modify shell startup files, or edit the
  global OpenCode configuration without explicit approval.
- `sudo` is denied, including `env sudo`, `command sudo`, and absolute paths.
- Prefer project-local pinned toolchains under `.scratch/toolchains` only when
  version compatibility requires it.

## Sub-agents
- Sub-agents inherit these constraints; do not delegate an external-access
  decision to a sub-agent.
- Keep `explore` read-only: its shell/bash is denied. Do not let sub-agents
  edit or launch further sub-agents without approval.

## Engineering Practices & Human-in-the-Loop

Core invariant: automation may TIGHTEN guarantees; any LOOSENING (removing a
check, skipping a review, loosening a permission, disabling a gate) requires
explicit human approval.

The full project-agnostic engineering-practices and HITL doctrine is written to
`docs/engineering-practices.md` (kept out of always-loaded context). Use
`/adopt-best-practices` for project-specific recommendations.
"""

PRACTICES_DOC = """# Engineering Practices & Human-in-the-Loop

policy_version: {policy_version}

This document is project-agnostic. It defines minimum guarantees and where a
human must be in the loop. Language- or stack-specific tools and owners are
proposed per project by `/adopt-best-practices`; they are not hardcoded here.

How this is enforced: `docs/agent-policy.md` is loaded via `instructions`
(instructed behavior); runtime/sandbox constraints live in the
`permission`/`permissions` block; human merge/tag gates SHOULD be enforced by the
platform's branch-protection rules and CODEOWNERS (see below).

## Core invariant
Automation may TIGHTEN guarantees; any LOOSENING (removing a check, skipping a
review, loosening a permission, disabling a gate) requires explicit human approval.

## Automated guarantees (must pass)
- Change discipline: small single-purpose changes; meaningful commits; PR flow;
  linear/protected default branch.
- Build and tests pass before merge.
- Lint/format/type-or-static analysis pass in CI (tool chosen per project).
- Behavior changes carry tests; coverage minimums are configured in the project's
  native CI/test-tool configuration (for example test-runner thresholds or a CI
  coverage job), not as a toolkit policy schema or gate framework.
- Reproducible builds: pinned dependencies/lockfiles; checksummed release artifacts.
- Secret scanning and dependency-vulnerability review; no secrets in version control.
- Packaging verified: the distributable installs/starts.
- Idempotent, safe re-runs (no spurious diffs/backups).
- Docs-as-code: usage docs, CHANGELOG, decision records, deprecation policy.
- Safe defaults: least privilege; external access asked/denied; destructive
  actions preview by default; overwrites backed up.

## Human-in-the-loop checkpoints
Who approves is defined by the project's branch-protection rules and CODEOWNERS,
not hardcoded here.
- Merge approval (a human reviews the diff before merge).
- Release approval (a human signs off before tagging/publishing).
- Destructive/irreversible operations (force-push, deletion, migrations,
  global-config writes, spend over a threshold).
- Weakening safety (ties to the core invariant).
- Architecture / API-contract / deprecation decisions.
- Cost/quality tradeoffs (model/tier/selection strategy).
- Ambiguity: stop and ask; no silent scope creep.
- External data / privacy / retention decisions.
- Incident and rollback sign-off.
- Session-handoff QA: a human confirms `/handoff` and `/resume` match workspace state.
- User-experience sign-off (accessibility, keyboard/screen-reader use, states,
  copy/i18n, permissions/consent, docs): evidence is required and approval is
  recorded via PR review, design record, or checklist; no automated score.

## Recommended platform settings (manual; not enforceable in-repo)
- Require an approving review and passing status checks before merge.
- Require linear history; block force-push and deletion on the default branch.
- Protect release tags; require human sign-off before publishing.
- Use CODEOWNERS for sensitive paths and require code-owner review.
"""


def verify_written_config(
    config_text: str, permission_format: str, global_cfg: dict | None = None
) -> bool:
    """Semantic check for a candidate config. Missing CLI is non-fatal; mismatches fail."""
    resolved, detail = resolve_config_text(config_text)
    if resolved is None:
        if "unavailable" in detail:
            return True
        print(
            f"Error: could not resolve written config for verification: {detail}",
            file=sys.stderr,
        )
        return False
    problems = semantic_problems(resolved, permission_format, global_cfg)
    if problems:
        print("Error: candidate config failed semantic verification:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return False
    return True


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


def _write_doc(path: Path, content: str, dry_run: bool, changes: list[str]) -> None:
    """Write a generated doc, backing up an existing differing copy (never silent)."""
    existing = path.read_text(encoding="utf-8") if path.exists() else None
    if existing == content:
        return
    changes.append(f"write {path}")
    if dry_run:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if existing is not None:
        backup = next_backup_path(path, backup_dir=path.parent)
        backup.write_text(existing, encoding="utf-8")
        changes.append(f"backup {path} -> {backup}")
    path.write_text(content, encoding="utf-8")


def write_policy_doc(root: Path, dry_run: bool, changes: list[str]) -> None:
    _write_doc(
        root / "docs" / "agent-policy.md",
        POLICY_DOC.format(policy_version=POLICY_VERSION),
        dry_run,
        changes,
    )


def write_practices_doc(root: Path, dry_run: bool, changes: list[str]) -> None:
    _write_doc(
        root / "docs" / "engineering-practices.md",
        PRACTICES_DOC.format(policy_version=POLICY_VERSION),
        dry_run,
        changes,
    )


def write_config(
    config_path: Path,
    permission_format: str,
    dry_run: bool,
    changes: list[str],
    global_cfg: dict | None = None,
) -> bool:
    existing_cfg = {}
    original_text = ""
    if config_path.exists():
        original_text = config_path.read_text(encoding="utf-8")
        try:
            existing_cfg = parse_jsonc(original_text)
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Error parsing existing config {config_path}: {exc}", file=sys.stderr)
            return False

    cfg = existing_cfg if isinstance(existing_cfg, dict) else {}
    cfg.setdefault("$schema", "https://opencode.ai/config.json")
    cfg = apply_policy(cfg, permission_format, global_cfg)
    new_text = json.dumps(cfg, indent=2) + "\n"

    if existing_cfg == cfg:
        changes.append(f"unchanged {config_path}")
        return True

    ok, detail = validate_config_text(new_text)
    if not ok:
        print(f"Error: candidate config failed OpenCode validation: {detail}", file=sys.stderr)
        return False

    if dry_run:
        changes.append(f"write {config_path} ({permission_format} permissions)")
        return True

    if not verify_written_config(new_text, permission_format, global_cfg):
        return False

    changes.append(f"write {config_path} ({permission_format} permissions)")

    if config_path.exists():
        backup = next_backup_path(config_path, backup_dir=config_path.parent)
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(original_text)
        backup.chmod(0o600)
        changes.append(f"backup {config_path} -> {backup}")

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(new_text, encoding="utf-8")
    return True


def _install_commands(
    root: Path,
    dry_run: bool,
    changes: list[str],
    *,
    specs=None,
    on_conflict: str = "backup",
) -> bool:
    """Install project command templates through the shared command installer."""
    try:
        if specs is None:
            install_project_commands(root, dry_run, changes, on_conflict=on_conflict)
        else:
            install_project_commands(
                root,
                dry_run,
                changes,
                on_conflict=on_conflict,
                specs=specs,
            )
    except FileNotFoundError as exc:
        print(f"Error: missing template file: {exc}", file=sys.stderr)
        return False
    except CommandInstallError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return False
    return True


def _inside_git_worktree(root: Path) -> bool:
    """True when root is inside a git work tree (used to gate apply vs dry-run)."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, FileNotFoundError):
        return False
    return result.returncode == 0 and result.stdout.strip() == "true"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Initialize or refresh project directories, OpenCode permissions, and agent policy."
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vibe-toolkit {TOOLKIT_VERSION}",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help=(
            "Project root to initialize (default: current directory). Outside a "
            "git work tree, the run defaults to --dry-run (preview only)."
        ),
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
        help=(
            "Also install/update workflow and non-wiki practices commands "
            "(handoff/resume flavors, guard-project, adopt-best-practices, "
            "review-design, review-code, ux-review)."
        ),
    )
    parser.add_argument(
        "--install-wiki",
        action="store_true",
        help=(
            "Install wiki scaffold and wiki-tagged commands in addition to "
            "workflow/practices commands (implies --install-commands)."
        ),
    )
    parser.add_argument(
        "--skip-customized",
        action="store_true",
        help="Preserve customized command/wiki files instead of updating them.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned changes without writing anything.",
    )
    args = parser.parse_args()

    explicit_root = args.project_root is not None
    root = (args.project_root or Path.cwd()).expanduser().resolve()
    if not root.is_dir():
        print(f"Error: project root not found: {root}", file=sys.stderr)
        return 1

    # Safe default: outside a project, preview instead of mutating an arbitrary dir.
    dry_run = args.dry_run
    if not explicit_root and not dry_run and not _inside_git_worktree(root):
        print(
            f"Notice: {root} is not inside a project (git work tree); "
            "running as --dry-run. Re-run inside your project, pass "
            "--project-root, or 'git init' to apply.",
            file=sys.stderr,
        )
        dry_run = True

    config_path = args.config or (root / "opencode.jsonc")
    permission_format = (
        detect_permission_format()
        if args.permission_format == "auto"
        else args.permission_format
    )

    global_path = global_config_path()
    global_cfg = None
    if global_path is not None:
        try:
            global_cfg = load_config(global_path)
        except (OSError, ValueError) as exc:
            print(
                f"Error: could not read global config {global_path}: {exc}",
                file=sys.stderr,
            )
            return 1

    changes: list[str] = []
    ensure_scratch(root, dry_run, changes)
    update_gitignore(root, dry_run, changes)
    write_policy_doc(root, dry_run, changes)
    write_practices_doc(root, dry_run, changes)
    if not write_config(
        config_path, permission_format, dry_run, changes, global_cfg=global_cfg
    ):
        return 1
    install_commands = args.install_commands or args.install_wiki
    if install_commands:
        specs = select_commands(
            exclude_tags=() if args.install_wiki else ("wiki",)
        )
        if args.install_wiki:
            try:
                validate_scaffold_paths(root)
            except WikiScaffoldError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
        on_conflict = "skip" if args.skip_customized else "backup"
        if not _install_commands(
            root, dry_run, changes, specs=specs, on_conflict=on_conflict
        ):
            return 1
        if args.install_wiki:
            try:
                scaffold_wiki(
                    root,
                    dry_run=dry_run,
                    on_conflict=on_conflict,
                    changes=changes,
                )
            except WikiScaffoldError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1

    prefix = "[dry-run] " if dry_run else ""
    print(f"{prefix}Initialized or refreshed {root} (permission format: {permission_format}, policy_version: {POLICY_VERSION})")
    for change in changes:
        print(f"{prefix}- {change}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
