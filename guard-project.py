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
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

try:
    from toolkit_version import TOOLKIT_VERSION, detect_opencode
except ModuleNotFoundError:  # loaded via importlib without the repo root on sys.path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from toolkit_version import TOOLKIT_VERSION, detect_opencode

SCRIPT_DIR = Path(__file__).resolve().parent
POLICY_VERSION = 2
SCRATCH_SUBDIRS = ("tmp", "cache", "toolchains", "logs")
GITIGNORE_ENTRY = "/.scratch/"
POLICY_INSTRUCTION = "docs/agent-policy.md"
COMMAND_FILES = ("handoff.md", "resume.md", "handoff-auto.md", "resume-auto.md", "guard-project.md", "adopt-best-practices.md")

# Effects ordered weakest -> strongest; used to never downgrade an existing rule.
EFFECT_RANK = {"allow": 1, "ask": 2, "deny": 3}

SUDO_DENY_PATTERNS = (
    "sudo",
    "sudo *",
    "sudo -*",
    "sudo -* *",
    "env sudo *",
    "command sudo *",
    "/usr/bin/sudo *",
    "/bin/sudo *",
)

V1_PERMISSION = {
    "external_directory": "ask",
    "read": {
        "$HOME/.ssh/*": "deny",
        "$HOME/.aws/*": "deny",
        "$HOME/.gnupg/*": "deny",
    },
    "bash": {pattern: "deny" for pattern in SUDO_DENY_PATTERNS},
    "task": {"*": "ask", "explore": "allow", "general": "deny"},
}

# Ordered broad->narrow: V2 evaluates rules last-match-wins, so denies lead and
# the toolkit dir + live opencode DB are re-allowed afterwards.
V2_PERMISSIONS = [
    {"action": "external_directory", "resource": "*", "effect": "deny"},
    {"action": "external_directory", "resource": f"{SCRIPT_DIR}/*", "effect": "allow"},
    {
        "action": "external_directory",
        "resource": "$HOME/.local/share/opencode/opencode.db*",
        "effect": "allow",
    },
    {"action": "read", "resource": "$HOME/.ssh/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.aws/*", "effect": "deny"},
    {"action": "read", "resource": "$HOME/.gnupg/*", "effect": "deny"},
    *(
        {"action": "shell", "resource": pattern, "effect": "deny"}
        for pattern in SUDO_DENY_PATTERNS
    ),
    {"action": "subagent", "resource": "*", "effect": "ask"},
    {"action": "subagent", "resource": "explore", "effect": "allow"},
    {"action": "subagent", "resource": "general", "effect": "deny"},
]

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
- Behavior changes carry tests; a coverage expectation is defined.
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

## Recommended platform settings (manual; not enforceable in-repo)
- Require an approving review and passing status checks before merge.
- Require linear history; block force-push and deletion on the default branch.
- Protect release tags; require human sign-off before publishing.
- Use CODEOWNERS for sensitive paths and require code-owner review.
"""


def strip_jsonc(text: str) -> str:
    """Remove // line/block comments and trailing commas outside strings."""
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

def _stronger_effect(a: str, b: str) -> str:
    """Return the stronger of two effects (deny > ask > allow)."""
    return a if EFFECT_RANK.get(a, 0) >= EFFECT_RANK.get(b, 0) else b


def merge_permission(base: dict, desired: dict) -> dict:
    """Merge desired permission rules into base without weakening existing values."""
    merged = dict(base)
    for key, want in desired.items():
        have = merged.get(key)
        if have is None:
            merged[key] = want
        elif isinstance(have, dict) and isinstance(want, dict):
            merged[key] = merge_permission(have, want)
        elif isinstance(have, str) and isinstance(want, str):
            merged[key] = _stronger_effect(have, want)
        elif isinstance(have, str) and isinstance(want, dict):
            # Normalize a bare effect into a wildcard rule, then merge specifics.
            merged[key] = merge_permission({"*": have}, want)
        elif isinstance(have, dict) and isinstance(want, str):
            merged[key] = merge_permission(have, {"*": want})
        else:
            # Unknown types: keep the existing value rather than risk weakening it.
            merged[key] = have
    return merged


def _perm_effect(value, resource: str):
    """Effective effect for a resource given a bare string or a rule map."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        if resource in value:
            return value[resource]
        return value.get("*")
    return None


def add_policy_instruction(cfg: dict) -> dict:
    """Ensure the agent policy doc is referenced by the project's instructions."""
    existing = cfg.get("instructions")
    if existing is None:
        cfg["instructions"] = [POLICY_INSTRUCTION]
    elif isinstance(existing, str):
        if existing != POLICY_INSTRUCTION:
            cfg["instructions"] = [existing, POLICY_INSTRUCTION]
    elif isinstance(existing, list):
        if POLICY_INSTRUCTION not in existing:
            cfg["instructions"] = existing + [POLICY_INSTRUCTION]
    else:
        print(
            "Warning: 'instructions' is neither a string nor a list; leaving as-is.",
            file=sys.stderr,
        )
    return cfg


def isolated_env(home: Path) -> dict:
    env = os.environ.copy()
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
        "SNAP_REAL_HOME": str(home),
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


def resolve_config_text(config_text: str) -> tuple[dict | None, str]:
    """Return the CLI-resolved config (isolated HOME + empty cwd), or (None, detail)."""
    opencode = shutil.which("opencode")
    if not opencode:
        return None, "opencode CLI unavailable"
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        project = home / "project"
        project.mkdir()
        config_dir = home / ".config" / "opencode"
        config_dir.mkdir(parents=True)
        (config_dir / "opencode.jsonc").write_text(config_text, encoding="utf-8")
        result = subprocess.run(
            [opencode, "debug", "config", "--pure"],
            cwd=project,
            env=isolated_env(home),
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            return None, (result.stderr or result.stdout or "").strip()
        try:
            return json.loads(result.stdout), ""
        except json.JSONDecodeError as exc:
            return None, f"could not parse resolved config: {exc}"


def _last_rule_effect(rules: list, action: str, resource: str) -> str | None:
    effect = None
    for rule in rules:
        if (
            isinstance(rule, dict)
            and rule.get("action") == action
            and rule.get("resource") == resource
        ):
            effect = rule.get("effect", effect)
    return effect


def semantic_problems(resolved: dict, permission_format: str) -> list[str]:
    """Return a list of policy expectations the resolved config fails to meet."""
    problems: list[str] = []

    instructions = resolved.get("instructions")
    if isinstance(instructions, list):
        has_policy = POLICY_INSTRUCTION in instructions
    else:
        has_policy = instructions == POLICY_INSTRUCTION
    if not has_policy:
        problems.append(f"instructions missing {POLICY_INSTRUCTION}")

    secrets = ("$HOME/.ssh/*", "$HOME/.aws/*", "$HOME/.gnupg/*")

    if permission_format == "v2":
        rules = resolved.get("permissions")
        if not isinstance(rules, list):
            problems.append("missing 'permissions' ruleset")
            return problems
        if _last_rule_effect(rules, "external_directory", "*") != "deny":
            problems.append("external_directory '*' is not denied")
        for resource in (f"{SCRIPT_DIR}/*", "$HOME/.local/share/opencode/opencode.db*"):
            if _last_rule_effect(rules, "external_directory", resource) != "allow":
                problems.append(f"external_directory allow missing for {resource}")
        for secret in secrets:
            if _last_rule_effect(rules, "read", secret) != "deny":
                problems.append(f"read {secret} not denied")
        if _last_rule_effect(rules, "shell", "sudo *") != "deny":
            problems.append("shell 'sudo *' not denied")
        agents = resolved.get("agents") if isinstance(resolved.get("agents"), dict) else {}
        explore = agents.get("explore") if isinstance(agents.get("explore"), dict) else {}
        eperms = explore.get("permissions") if isinstance(explore.get("permissions"), list) else []
        if _last_rule_effect(eperms, "shell", "*") != "deny":
            problems.append("agents.explore shell not denied")
    else:
        perm = resolved.get("permission") if isinstance(resolved.get("permission"), dict) else {}
        if perm.get("external_directory") not in ("ask", "deny"):
            problems.append("external_directory is not ask/deny")
        read = perm.get("read")
        for secret in secrets:
            if _perm_effect(read, secret) != "deny":
                problems.append(f"read {secret} not denied")
        bash = perm.get("bash")
        if _perm_effect(bash, "sudo *") != "deny":
            problems.append("bash 'sudo *' not denied")
        agents = resolved.get("agent") if isinstance(resolved.get("agent"), dict) else {}
        explore = agents.get("explore") if isinstance(agents.get("explore"), dict) else {}
        eperm = explore.get("permission") if isinstance(explore.get("permission"), dict) else {}
        if _perm_effect(eperm.get("bash"), "*") != "deny":
            problems.append("agent.explore bash not denied")

    return problems


def verify_written_config(config_text: str, permission_format: str) -> bool:
    """Semantic check for a candidate config. Missing CLI is non-fatal; mismatches fail."""
    resolved, detail = resolve_config_text(config_text)
    if resolved is None:
        if "unavailable" in detail:
            return True
        print(
            f"Error: could not resolve candidate config for verification: {detail}",
            file=sys.stderr,
        )
        return False
    problems = semantic_problems(resolved, permission_format)
    if problems:
        print("Error: candidate config failed semantic verification:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return False
    return True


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
        rules = [dict(rule) for rule in existing] if isinstance(existing, list) else []
        for desired in V2_PERMISSIONS:
            same = [
                rule
                for rule in rules
                if isinstance(rule, dict)
                and rule.get("action") == desired["action"]
                and rule.get("resource") == desired["resource"]
            ]
            # Never append a rule weaker than one already present (last-match-wins).
            if any(
                EFFECT_RANK.get(rule.get("effect"), 0)
                >= EFFECT_RANK.get(desired["effect"], 0)
                for rule in same
            ):
                continue
            rules.append(dict(desired))
        out["permissions"] = rules

        agents = out.get("agents") if isinstance(out.get("agents"), dict) else {}
        explore = agents.get("explore") if isinstance(agents.get("explore"), dict) else {}
        perms = (
            list(explore["permissions"])
            if isinstance(explore.get("permissions"), list)
            else []
        )
        deny_shell = {"action": "shell", "resource": "*", "effect": "deny"}
        if not any(
            isinstance(rule, dict)
            and rule.get("action") == "shell"
            and rule.get("resource") == "*"
            and EFFECT_RANK.get(rule.get("effect"), 0) >= EFFECT_RANK["deny"]
            for rule in perms
        ):
            perms.append(deny_shell)
        explore["permissions"] = perms
        agents["explore"] = explore
        out["agents"] = agents
    else:
        existing = out.get("permission")
        base = existing if isinstance(existing, dict) else {}
        out["permission"] = merge_permission(base, V1_PERMISSION)

        agents = out.get("agent") if isinstance(out.get("agent"), dict) else {}
        explore = agents.get("explore") if isinstance(agents.get("explore"), dict) else {}
        perm = (
            explore.get("permission")
            if isinstance(explore.get("permission"), dict)
            else {}
        )
        bash_perm = perm.get("bash")
        if isinstance(bash_perm, dict):
            bash_perm = merge_permission(bash_perm, {"*": "deny"})
        elif isinstance(bash_perm, str):
            bash_perm = _stronger_effect(bash_perm, "deny")
        else:
            bash_perm = {"*": "deny"}
        perm["bash"] = bash_perm
        explore["permission"] = perm
        agents["explore"] = explore
        out["agent"] = agents

    return add_policy_instruction(out)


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
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = path.with_name(f"{path.name}.{timestamp}.bak")
        n = 1
        while backup.exists():
            backup = path.with_name(f"{path.name}.{timestamp}.{n}.bak")
            n += 1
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
    skip_validation: bool = False,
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

    ok, detail = (True, "skipped (OpenCode v2: v1 line preview only)")
    if not skip_validation:
        ok, detail = validate_config_text(new_text)
    if not ok:
        print(f"Error: candidate config failed OpenCode validation: {detail}", file=sys.stderr)
        return False

    if dry_run:
        changes.append(f"write {config_path} ({permission_format} permissions)")
        return True

    if not verify_written_config(new_text, permission_format):
        return False

    changes.append(f"write {config_path} ({permission_format} permissions)")

    if config_path.exists():
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = config_path.with_name(f"{config_path.name}.{timestamp}.bak")
        n = 1
        while backup.exists():
            backup = config_path.with_name(f"{config_path.name}.{timestamp}.{n}.bak")
            n += 1
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(original_text)
        backup.chmod(0o600)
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
        help="Also install/update the handoff, resume, and guard-project command files.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned changes without writing anything.",
    )
    args = parser.parse_args()

    opcode = detect_opencode()
    if opcode.is_v2 and not args.dry_run:
        print(
            "Error: vibe-toolkit 1.x targets OpenCode v1, but OpenCode v2 was detected.\n"
            "Upgrade to vibe-toolkit 2.x to apply guardrails on OpenCode v2, or "
            "re-run with --dry-run to preview.",
            file=sys.stderr,
        )
        return 1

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
    if args.permission_format != "auto":
        permission_format = args.permission_format
    elif opcode.is_v2:
        # v1 line emits v1 rules only; never probe --pure on OpenCode v2.
        permission_format = "v1"
    else:
        permission_format = detect_permission_format()

    changes: list[str] = []
    ensure_scratch(root, dry_run, changes)
    update_gitignore(root, dry_run, changes)
    write_policy_doc(root, dry_run, changes)
    write_practices_doc(root, dry_run, changes)
    if not write_config(
        config_path,
        permission_format,
        dry_run,
        changes,
        skip_validation=opcode.is_v2,
    ):
        return 1
    if args.install_commands:
        install_commands(root, dry_run, changes)

    prefix = "[dry-run] " if dry_run else ""
    print(f"{prefix}Initialized or refreshed {root} (permission format: {permission_format}, policy_version: {POLICY_VERSION})")
    for change in changes:
        print(f"{prefix}- {change}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
