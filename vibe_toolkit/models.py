"""Model selection and model configuration owner."""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

from .config_io import parse_jsonc

DEFAULT_COMPLEX_MODEL = "openrouter/anthropic/claude-sonnet-4.6"
DEFAULT_ROUTINE_MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"
DEFAULT_EXPLORE_MODEL = "openrouter/deepseek/deepseek-v4.1-flash-1017"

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render OpenCode model config templates.")
    sub = parser.add_subparsers(dest="command", required=True)
    render_parser = sub.add_parser("render", help="Render a model config template.")
    render_parser.add_argument("--format", choices=("v1", "v2"), required=True)
    render_parser.add_argument("--profile-defaults", action="store_true")
    render_parser.add_argument("--models-file")
    render_parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if args.command == "render":
        return _cmd_render(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
