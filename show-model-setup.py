#!/usr/bin/env python3
"""
Show OpenCode model setup configuration: global, local, effective, and TUI state.

Usage: show-model-setup.py [--global] [--local] [--effective] [--state] [--json] [--project-root PATH]

Section flags select which config views to print; with none given, all three are
shown. --state is additive: it also prints the TUI model state.
  --global        Show the global ~/.config/opencode config
  --local         Show the project-local opencode.jsonc
  --effective     Show merged config (local over global)
  --state         Also read and show the TUI model state
  --json          Output as JSON instead of human-readable text
  --project-root  Set the project root (default: git top-level or cwd)

Default (no section flags): global + local + effective, with a TUI hint.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from opencode_config import (
    extract_configured_models,
    deep_merge,
    strip_jsonc,
)


def _home_base() -> Path:
    """Get home directory, respecting SNAP_REAL_HOME."""
    snap_home = os.environ.get("SNAP_REAL_HOME")
    return Path(snap_home) if snap_home else Path.home()


def _config_home() -> Path:
    """Get XDG_CONFIG_HOME, respecting SNAP_REAL_HOME."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg)
    base = _home_base()
    return base / ".config"


def _state_home() -> Path:
    """Get XDG_STATE_HOME, respecting SNAP_REAL_HOME."""
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        return Path(xdg)
    base = _home_base()
    return base / ".local" / "state"


def _get_project_root(project_root_arg: Optional[str]) -> Path:
    """Resolve project root from arg or git top-level or cwd."""
    if project_root_arg:
        return Path(project_root_arg).expanduser().resolve()

    try:
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=Path.cwd(),
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode == 0:
            return Path(result.stdout.strip())
    except (OSError, FileNotFoundError):
        pass

    return Path.cwd()


def _find_config_file(directory: Path) -> Optional[Path]:
    """Find opencode.jsonc or opencode.json in directory; .jsonc takes precedence."""
    for name in ("opencode.jsonc", "opencode.json"):
        candidate = directory / name
        if candidate.is_file():
            return candidate
    return None


def _load_config(config_path: Optional[Path]) -> Optional[dict]:
    """Load and parse a config file. Return None if not found, raise on parse error."""
    if not config_path or not config_path.exists():
        return None

    raw = config_path.read_text(encoding="utf-8")
    return json.loads(strip_jsonc(raw))


def _effective_entries(
    global_cfg: Optional[dict], local_cfg: Optional[dict]
) -> list[dict]:
    """Merge local over global and return ``[{key, model, source}]`` model entries.

    The merge happens before extraction so that an agent disabled in the local
    config is not resurrected from the global config.
    """
    effective: dict = {}
    if global_cfg:
        effective = deep_merge({}, global_cfg)
    if local_cfg:
        effective = deep_merge(effective, local_cfg)

    def local_defines(*keys: str) -> bool:
        node = local_cfg
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return False
            node = node[key]
        return True

    entries: list[dict] = []

    for top_key in ("model", "small_model"):
        val = effective.get(top_key)
        if isinstance(val, str) and val.strip():
            source = "local" if local_defines(top_key) else "global"
            entries.append({"key": top_key, "model": val.strip(), "source": source})

    agents = effective.get("agent")
    if isinstance(agents, dict):
        for agent_name, agent_cfg in agents.items():
            if not isinstance(agent_cfg, dict) or agent_cfg.get("disable", False):
                continue
            model_id = agent_cfg.get("model")
            if isinstance(model_id, str) and model_id.strip():
                source = (
                    "local"
                    if local_defines("agent", agent_name, "model")
                    else "global"
                )
                entries.append({
                    "key": f"agent.{agent_name}.model",
                    "model": model_id.strip(),
                    "source": source,
                })

    return entries


def show_text(
    global_path: Optional[Path],
    local_path: Optional[Path],
    global_cfg: Optional[dict],
    local_cfg: Optional[dict],
    global_err: Optional[str],
    local_err: Optional[str],
    state_path: Optional[Path],
    state_data: Optional[dict],
    show_global: bool,
    show_local: bool,
    show_effective: bool,
    show_state: bool,
) -> str:
    """Generate human-readable text output."""
    lines = []

    if show_global:
        if global_path:
            lines.append(f"GLOBAL CONFIG: {global_path}")
            if global_cfg is not None:
                try:
                    entries = extract_configured_models(global_path)
                    for key, model_id in entries:
                        lines.append(f"  {key:<25} {model_id}")
                except Exception as e:
                    lines.append(f"  (error reading config: {e})")
            elif global_err:
                lines.append(f"  (malformed: {global_err})")
            else:
                lines.append("  (not found)")
        else:
            lines.append("GLOBAL CONFIG: (not found)")
        lines.append("")

    if show_local:
        if local_path:
            lines.append(f"LOCAL CONFIG: {local_path}")
            if local_cfg is not None:
                try:
                    entries = extract_configured_models(local_path)
                    for key, model_id in entries:
                        lines.append(f"  {key:<25} {model_id}")
                except Exception as e:
                    lines.append(f"  (error reading config: {e})")
            elif local_err:
                lines.append(f"  (malformed: {local_err})")
            else:
                lines.append("  (not found)")
        else:
            lines.append("LOCAL CONFIG: (not found)")
        lines.append("")

    if show_effective:
        lines.append("EFFECTIVE CONFIG (local over global)")
        try:
            entries = _effective_entries(global_cfg, local_cfg)
            if entries:
                for entry in entries:
                    lines.append(
                        f"  {entry['key']:<25} {entry['model']:<42} "
                        f"[{entry['source']}]"
                    )
            else:
                lines.append("  (no models configured)")
        except Exception as e:
            lines.append(f"  (error computing effective: {e})")
        lines.append("")

    if show_state:
        if state_path:
            lines.append(f"TUI STATE: {state_path}")
            if state_data:
                # Pretty-print the state structure
                lines.append(f"  {json.dumps(state_data, indent=2).replace(chr(10), chr(10)+'  ')}")
            else:
                lines.append("  (not found or malformed)")
        else:
            lines.append("TUI STATE: (not found)")
        lines.append("")
    elif not show_state and (show_global or show_local or show_effective):
        # Print hint when state is not requested but config sections are shown
        lines.append("TUI state: not checked (use --state)")

    return "\n".join(lines).rstrip()


def show_json(
    global_path: Optional[Path],
    local_path: Optional[Path],
    global_cfg: Optional[dict],
    local_cfg: Optional[dict],
    state_path: Optional[Path],
    state_data: Optional[dict],
    project_root: Path,
    show_global: bool,
    show_local: bool,
    show_effective: bool,
    show_state: bool,
) -> str:
    """Generate JSON output."""

    def config_section(path: Optional[Path], show: bool) -> Optional[dict]:
        if not show:
            return None
        if not path:
            return {"path": None, "found": False, "entries": []}

        try:
            entries = extract_configured_models(path)
            return {
                "path": str(path),
                "found": True,
                "entries": [{"key": k, "model": m} for k, m in entries],
            }
        except Exception as e:
            return {
                "path": str(path),
                "found": True,
                "entries": [],
                "error": str(e),
            }

    def effective_section(show: bool) -> Optional[dict]:
        if not show:
            return None
        try:
            return {"entries": _effective_entries(global_cfg, local_cfg)}
        except Exception as e:
            return {"error": str(e), "entries": []}

    def state_section(show: bool) -> Optional[dict]:
        if not show:
            if show_global or show_local or show_effective:
                return {"checked": False, "hint": "TUI state: not checked (use --state)"}
            return None

        if not state_path:
            return {"checked": False, "path": None, "found": False}

        return {
            "checked": True,
            "path": str(state_path),
            "found": state_data is not None,
            "data": state_data,
        }

    output = {
        "project_root": str(project_root),
        "global": config_section(global_path, show_global),
        "local": config_section(local_path, show_local),
        "effective": effective_section(show_effective),
        "state": state_section(show_state),
    }

    return json.dumps(output, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Show OpenCode model setup configuration.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--global", action="store_true", help="Show global config")
    parser.add_argument("--local", action="store_true", help="Show local project config")
    parser.add_argument("--effective", action="store_true", help="Show merged effective config")
    parser.add_argument("--state", action="store_true", help="Show TUI state")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--project-root", help="Project root (default: git top-level or cwd)")

    args = parser.parse_args()

    # Section flags select config views; with none, show all three. --state is
    # additive (it never hides config sections).
    global_flag = getattr(args, "global")
    any_section = global_flag or args.local or args.effective
    if any_section:
        show_global = global_flag
        show_local = args.local
        show_effective = args.effective
    else:
        show_global = show_local = show_effective = True
    show_state = args.state

    project_root = _get_project_root(args.project_root)
    if args.project_root and not project_root.is_dir():
        print(f"Error: --project-root '{args.project_root}' not found.", file=sys.stderr)
        return 1

    # Resolve paths
    global_config_dir = _config_home() / "opencode"
    global_path = _find_config_file(global_config_dir)

    local_path = _find_config_file(project_root)

    state_path = _state_home() / "opencode" / "model.json"

    # A config is needed for display OR as an input to the effective merge.
    need_global = show_global or show_effective
    need_local = show_local or show_effective

    global_cfg = None
    global_err = None
    if need_global and global_path:
        try:
            global_cfg = _load_config(global_path)
        except Exception as e:
            global_err = str(e)
            global_cfg = None

    local_cfg = None
    local_err = None
    if need_local and local_path:
        try:
            local_cfg = _load_config(local_path)
        except Exception as e:
            local_err = str(e)
            local_cfg = None

    # Load state only if requested
    state_data = None
    if show_state and state_path.exists():
        try:
            state_data = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state_data = None

    # Generate output
    if args.json:
        output = show_json(
            global_path, local_path, global_cfg, local_cfg,
            state_path, state_data, project_root,
            show_global, show_local, show_effective, show_state,
        )
    else:
        output = show_text(
            global_path, local_path, global_cfg, local_cfg,
            global_err, local_err,
            state_path, state_data,
            show_global, show_local, show_effective, show_state,
        )

    print(output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
