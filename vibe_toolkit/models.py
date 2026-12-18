"""Model selection and model configuration owner."""

from __future__ import annotations

import argparse
import copy
import difflib
import json
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .catalogs import MODEL_TIERS
from .config_io import (
    config_home,
    deep_merge,
    detect_permission_format,
    merge_config,
    parse_jsonc,
    validate_config_text,
)
from .fsutil import atomic_write_text, backup_file, next_backup_path, timestamp_now
from .version import TOOLKIT_VERSION

DEFAULT_COMPLEX_MODEL = f"openrouter/{MODEL_TIERS['frontier'][0]}"
DEFAULT_ROUTINE_MODEL = f"openrouter/{MODEL_TIERS['cheap'][0]}"
DEFAULT_EXPLORE_MODEL = f"openrouter/{MODEL_TIERS['cheap'][0]}"

COMPLEX_DESCRIPTION = (
    "Frontier model for multi-file refactors, architecture, and complex debugging"
)
ROUTINE_DESCRIPTION = (
    "Fast, low-cost model for single-file edits, tests, and routine tasks"
)
REVIEW_DESCRIPTION = (
    "Reviews changes for bugs, security issues, and regressions"
)

COMPACTION = {
    "auto": True,
    "keep": {"tokens": 15000},
    "buffer": "20%",
}


def render_template(permission_format: str, profile_defaults: bool = False) -> dict:
    """Return the model-owned config template for the given OpenCode schema."""
    agents_key = "agents" if permission_format == "v2" else "agent"
    agents: dict = {
        "complex": {
            "mode": "primary",
            "description": COMPLEX_DESCRIPTION,
            "model": DEFAULT_COMPLEX_MODEL,
            "color": "warning",
        },
        "routine": {
            "mode": "primary",
            "description": ROUTINE_DESCRIPTION,
            "model": DEFAULT_ROUTINE_MODEL,
            "color": "success",
        },
        "explore": {
            "mode": "subagent",
            "model": DEFAULT_EXPLORE_MODEL,
        },
    }
    if profile_defaults:
        agents["build"] = (
            {"disabled": True} if permission_format == "v2" else {"disable": True}
        )

    cfg: dict = {
        "$schema": "https://opencode.ai/config.json",
        "model": DEFAULT_COMPLEX_MODEL,
        "small_model": DEFAULT_ROUTINE_MODEL,
        agents_key: agents,
    }
    if profile_defaults:
        cfg["compaction"] = copy.deepcopy(COMPACTION)
    return cfg


def configured_model_entries(cfg: dict) -> list[tuple[tuple[str, ...], str]]:
    """Return (config key path tuple, model id) for active v1/v2 model entries."""
    entries: list[tuple[tuple[str, ...], str]] = []
    if not isinstance(cfg, dict):
        return entries
    for top_key in ("model", "small_model"):
        val = cfg.get(top_key)
        if isinstance(val, str) and val.strip():
            entries.append(((top_key,), val.strip()))

    for agents_key, disabled_key in (("agent", "disable"), ("agents", "disabled")):
        agents = cfg.get(agents_key)
        if not isinstance(agents, dict):
            continue
        for agent_name, agent_cfg in agents.items():
            if not isinstance(agent_cfg, dict) or agent_cfg.get(disabled_key, False):
                continue
            model_id = agent_cfg.get("model")
            if isinstance(model_id, str) and model_id.strip():
                entries.append(
                    ((agents_key, agent_name, "model"), model_id.strip())
                )
    return entries


def extract_configured_models(config_path: Path) -> list[tuple[str, str]]:
    """Return (config key path, model id) tuples from an OpenCode JSONC file."""
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found at: {config_path}")

    cfg = parse_jsonc(config_path.read_text(encoding="utf-8"))
    return [
        (".".join(parts), model)
        for parts, model in configured_model_entries(cfg)
    ]


def validate_candidates(override_file: Path) -> tuple[bool, str]:
    """Validate a candidate model override file (permissive JSONC object)."""
    if not override_file.exists():
        return False, f"File not found: {override_file}"

    try:
        data = parse_jsonc(override_file.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return False, f"JSON parse error: {exc}"

    if not isinstance(data, dict):
        return False, "Root must be a JSON object"

    if "models" in data:
        models = data["models"]
        if not isinstance(models, list):
            return False, "'models' key must be a list"
        for idx, item in enumerate(models):
            if not isinstance(item, str):
                return False, f"'models[{idx}]' must be a string, got {type(item).__name__}"

    return True, "valid"


def _clean_model_id(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def apply_models_file(cfg: dict, models: dict) -> dict:
    """Apply candidate model substitutions to a template."""
    complex_id = _clean_model_id(models.get("complex", ""))
    routine_id = _clean_model_id(models.get("routine", ""))
    explore_id = _clean_model_id(models.get("explore", ""))
    plan_id = _clean_model_id(models.get("plan", ""))
    review_id = _clean_model_id(models.get("review", ""))
    explore_id = explore_id or routine_id
    if not complex_id or not routine_id:
        raise ValueError(
            "--models-file must contain non-empty 'complex' and 'routine' keys."
        )

    complex_or = f"openrouter/{complex_id}"
    routine_or = f"openrouter/{routine_id}"
    explore_or = f"openrouter/{explore_id}"

    out = dict(cfg)
    out["model"] = complex_or
    out["small_model"] = explore_or
    agents_key = "agents" if "agents" in out else "agent"
    agents = dict(out.get(agents_key)) if isinstance(out.get(agents_key), dict) else {}
    for name, model_id in (
        ("complex", complex_or),
        ("routine", routine_or),
        ("explore", explore_or),
    ):
        agent = dict(agents.get(name)) if isinstance(agents.get(name), dict) else {}
        agent["model"] = model_id
        agents[name] = agent
    if plan_id:
        agent = dict(agents.get("plan")) if isinstance(agents.get("plan"), dict) else {}
        agent["model"] = f"openrouter/{plan_id}"
        agents["plan"] = agent
    if review_id:
        agent = dict(agents.get("review")) if isinstance(agents.get("review"), dict) else {}
        agent.setdefault("mode", "primary")
        agent.setdefault("description", REVIEW_DESCRIPTION)
        agent["model"] = f"openrouter/{review_id}"
        agents["review"] = agent
    out[agents_key] = agents
    return out


class ModelSetupError(Exception):
    """Raised when a model config update cannot be planned safely."""


@dataclass
class ModelSetupPlan:
    target: Path
    config_dir: Path
    backup_dir: Path
    mode_desc: str
    candidate_text: str
    existing_target_text: str | None
    backups: list[tuple[Path, Path]]
    timestamp: str
    validation_detail: str = ""
    overrides: list[str] = field(default_factory=list)

    def dry_run_lines(self) -> list[str]:
        lines = [
            f"[dry-run] Mode: {self.mode_desc}",
            f"[dry-run] Target file: {self.target}",
        ]
        for existing, backup in self.backups:
            lines.append(f"[dry-run] Backup: {existing} -> {backup} (600)")
        if self.existing_target_text is not None:
            lines.extend(
                difflib.unified_diff(
                    self.existing_target_text.splitlines(),
                    self.candidate_text.splitlines(),
                    fromfile=str(self.target),
                    tofile=str(self.target),
                    lineterm="",
                )
            )
        else:
            lines.extend(self.candidate_text.splitlines())
        return lines

    def apply(self) -> list[str]:
        lines: list[str] = []
        if not self.config_dir.exists():
            self.config_dir.mkdir(parents=True, exist_ok=True)
            self.config_dir.chmod(0o755)
        for existing, backup in self.backups:
            if not self.backup_dir.exists():
                self.backup_dir.mkdir(parents=True, exist_ok=True)
                self.backup_dir.chmod(0o700)
            backup_file(
                existing,
                timestamp=self.timestamp,
                backup_dir=self.backup_dir,
                mode=0o600,
            )
            lines.append(f"Backed up: {existing} -> {backup} (600)")
        mode = (
            stat.S_IMODE(self.target.stat().st_mode)
            if self.target.is_file()
            else 0o644
        )
        atomic_write_text(self.target, self.candidate_text, mode=mode)
        lines.append(f"Installed ({self.mode_desc}): {self.target}")
        return lines


def prepare_model_setup(
    scope: str,
    project_root: Path,
    models_file: Path | None,
    *,
    profile_defaults: bool = False,
    overwrite: bool = False,
    strict: bool = False,
    timestamp: str | None = None,
    config_target: Path | None = None,
) -> ModelSetupPlan:
    """Build a model-config install plan without modifying files."""
    if scope not in ("local", "global"):
        raise ModelSetupError(f"unknown model scope: {scope}")
    if config_target is not None:
        target = Path(config_target).expanduser().resolve()
        config_dir = target.parent
        backup_dir = config_dir / "backups"
    elif scope == "local":
        config_dir = project_root
        backup_dir = project_root / ".scratch" / "cache" / "model-choices-backups"
        target = config_dir / "opencode.jsonc"
    else:
        config_dir = config_home() / "opencode"
        backup_dir = config_dir / "backups"
        target = config_dir / "opencode.jsonc"
    permission_format = detect_permission_format()
    template = render_template(permission_format, profile_defaults=profile_defaults)
    if models_file is not None:
        try:
            models = parse_jsonc(Path(models_file).read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ModelSetupError(f"--models-file '{models_file}' not found.") from exc
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelSetupError(f"reading --models-file: {exc}") from exc
        if not isinstance(models, dict):
            raise ModelSetupError("reading --models-file: root must be a JSON object")
        try:
            template = apply_models_file(template, models)
        except ValueError as exc:
            raise ModelSetupError(str(exc)) from exc

    existing_source: Path | None = None
    if target.is_file():
        existing_source = target
    elif (config_dir / "opencode.json").is_file():
        existing_source = config_dir / "opencode.json"

    existing_cfg: dict | None = None
    if existing_source is not None:
        try:
            existing_cfg = parse_jsonc(existing_source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelSetupError(
                f"Error parsing existing config {existing_source}: {exc}"
            ) from exc
        if not isinstance(existing_cfg, dict):
            raise ModelSetupError(
                f"existing config {existing_source} root must be a JSON object"
            )

    overrides: list[str] = []
    if existing_cfg is not None and not overwrite:
        candidate, conflicts, overrides = merge_config(existing_cfg, template)
        if conflicts:
            raise ModelSetupError(
                "cannot merge incompatible values at: " + ", ".join(conflicts)
            )
        if strict and overrides:
            raise ModelSetupError(
                "template differs from existing values at: " + ", ".join(overrides)
            )
        mode_desc = f"merge from {existing_source}"
    elif existing_cfg is not None:
        candidate = deep_merge(existing_cfg, template)
        mode_desc = "overwrite"
    else:
        candidate = template
        mode_desc = "create"

    candidate_text = json.dumps(candidate, indent=2) + "\n"
    ok, detail = validate_config_text(candidate_text)
    if not ok:
        raise ModelSetupError(
            "candidate OpenCode configuration failed schema validation; "
            f"no files were modified.\n{detail}"
        )

    ts = timestamp or timestamp_now()
    backup_targets: list[Path] = []
    for candidate_file in (
        target,
        config_dir / "opencode.jsonc",
        config_dir / "opencode.json",
    ):
        if candidate_file.is_file() and candidate_file not in backup_targets:
            backup_targets.append(candidate_file)
    backups = [
        (file, next_backup_path(file, timestamp=ts, backup_dir=backup_dir))
        for file in backup_targets
    ]
    existing_target_text = (
        target.read_text(encoding="utf-8") if target.is_file() else None
    )
    return ModelSetupPlan(
        target=target,
        config_dir=config_dir,
        backup_dir=backup_dir,
        mode_desc=mode_desc,
        candidate_text=candidate_text,
        existing_target_text=existing_target_text,
        backups=backups,
        timestamp=ts,
        validation_detail=detail,
        overrides=overrides,
    )


def _cmd_render(args: argparse.Namespace) -> int:
    cfg = render_template(args.format, profile_defaults=args.profile_defaults)
    if args.models_file:
        try:
            models = parse_jsonc(Path(args.models_file).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"Error reading --models-file: {exc}", file=sys.stderr)
            return 1
        if not isinstance(models, dict):
            print(
                "Error reading --models-file: root must be a JSON object",
                file=sys.stderr,
            )
            return 1
        try:
            cfg = apply_models_file(cfg, models)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        agents_key = "agents" if "agents" in cfg else "agent"
        applied = (
            f"complex={cfg['model']}  "
            f"routine={cfg[agents_key]['routine']['model']}  "
            f"explore={cfg['small_model']}"
        )
        if "plan" in cfg[agents_key]:
            applied += f"  plan={cfg[agents_key]['plan']['model']}"
        if "review" in cfg[agents_key]:
            applied += f"  review={cfg[agents_key]['review']['model']}"
        print(f"Models applied: {applied}")
    Path(args.out).write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return 0


def _cmd_setup(args: argparse.Namespace) -> int:
    raw_project_root = args.project_root
    project_root = (
        Path(raw_project_root).expanduser().resolve()
        if raw_project_root
        else Path.cwd()
    )
    if (
        args.config is None
        and args.scope == "local"
        and not project_root.is_dir()
    ):
        print(
            f"Error: --project-root '{raw_project_root}' not found.",
            file=sys.stderr,
        )
        return 1
    try:
        plan = prepare_model_setup(
            args.scope,
            project_root,
            Path(args.models_file) if args.models_file else None,
            profile_defaults=args.profile_defaults,
            overwrite=args.overwrite,
            strict=args.strict,
            config_target=Path(args.config) if args.config else None,
        )
    except ModelSetupError as exc:
        message = str(exc)
        print(message if message.startswith("Error") else f"Error: {message}", file=sys.stderr)
        return 1

    if plan.overrides:
        print(
            "Template will override existing values at: "
            + ", ".join(plan.overrides)
        )
    if plan.validation_detail == "valid":
        print("Verified: candidate OpenCode config schema is valid.")
    elif "unavailable" in plan.validation_detail:
        print(
            "Warning: opencode CLI not found; skipped schema validation.",
            file=sys.stderr,
        )

    if args.dry_run:
        for line in plan.dry_run_lines():
            print(line)
        return 0
    try:
        lines = plan.apply()
    except (OSError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render and install OpenCode model config templates.")
    parser.add_argument(
        "--version",
        action="version",
        version=f"vibe-toolkit {TOOLKIT_VERSION}",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    render_parser = sub.add_parser("render", help="Render a model config template.")
    render_parser.add_argument("--format", choices=("v1", "v2"), required=True)
    render_parser.add_argument("--profile-defaults", action="store_true")
    render_parser.add_argument("--models-file")
    render_parser.add_argument("--out", required=True)
    setup_parser = sub.add_parser("setup", help="Plan and apply model config installation.")
    setup_parser.add_argument("--scope", choices=("local", "global"), default="global")
    setup_parser.add_argument("--project-root", default=None)
    setup_parser.add_argument("--config", default=None, help="Explicit config target path.")
    setup_parser.add_argument("--models-file")
    setup_parser.add_argument("--profile-defaults", action="store_true")
    setup_parser.add_argument("--overwrite", action="store_true")
    setup_parser.add_argument("--strict", action="store_true")
    setup_parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "render":
        return _cmd_render(args)
    if args.command == "setup":
        return _cmd_setup(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
