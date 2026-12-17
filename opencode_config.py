"""
Shared configuration utilities for Vibe toolkit.

Exports:
  - get_opencode_home: Get the OpenCode config home dir (snap-aware)
  - get_opencode_config_home: Get the OpenCode config dir (snap-aware)
  - strip_jsonc: Remove comments and trailing commas from JSONC
  - extract_configured_models: Extract configured model entries from a config file
  - deep_merge: Recursively merge dictionaries
  - backup_file: Create timestamped backup of a file
  - validate_config_with_opencode_cli: Validate JSONC with installed CLI
  - CANDIDATE_MODELS: List of recommended model IDs
  - MODEL_TIERS: Partition models into cost/capability tiers
  - validate_candidates: Permissive validator for candidate model override file
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any


CANDIDATE_MODELS = [
    # ZDR-compliant Flash & Reasoning models
    "deepseek/deepseek-v4.1-flash-1017",
    "z-ai/glm-5.3-flash",
    "openai/gpt-oss-120b",
    # Anthropic Claude 4.6 / 4.5
    "anthropic/claude-sonnet-4.6",
    "anthropic/claude-opus-4.6",
    "anthropic/claude-haiku-4.5",
    # OpenAI GPT-5.4
    "openai/gpt-5.4",
    "openai/gpt-5.4-mini",
    # Google Gemini 3 / 3.1
    "google/gemini-3.1-pro-preview",
    "google/gemini-3-flash-preview",
    # Qwen 3 Coder & Qwen 3.5
    "qwen/qwen3-coder",
    "qwen/qwen3-coder-next",
    "qwen/qwen3.5-397b-a17b",
    # DeepSeek V3.2
    "deepseek/deepseek-v3.2",
]


def get_opencode_home() -> Path:
    """
    Get the OpenCode home directory, accounting for snap confinement.
    
    In a snap environment, $SNAP_REAL_HOME points to the user's real home;
    otherwise, uses ~/.local/share/opencode.
    
    Returns the path to ~/.local/share/opencode (or $SNAP_REAL_HOME/.local/share/opencode).
    """
    snap_real_home = os.environ.get("SNAP_REAL_HOME")
    if snap_real_home:
        # Running in snap: use the real user home
        base = Path(snap_real_home)
    else:
        # Normal environment
        base = Path.home()
    
    return base / ".local" / "share" / "opencode"


def get_opencode_config_home() -> Path:
    """
    Get the OpenCode config home directory, accounting for snap confinement.
    
    In a snap environment, $SNAP_REAL_HOME points to the user's real home;
    otherwise, uses ~/.config/opencode.
    
    Returns the path to ~/.config/opencode (or $SNAP_REAL_HOME/.config/opencode).
    """
    snap_real_home = os.environ.get("SNAP_REAL_HOME")
    if snap_real_home:
        # Running in snap: use the real user home
        base = Path(snap_real_home)
    else:
        # Normal environment
        base = Path.home()
    
    return base / ".config" / "opencode"


# Capability tiers for auto-selection: partition candidates by cost/capability.

# Used by --auto-select to pick complex (frontier) vs routine/explore (cheap).
MODEL_TIERS = {
    "frontier": [
        "anthropic/claude-sonnet-4.6",
        "anthropic/claude-opus-4.6",
        "openai/gpt-5.4",
        "google/gemini-3.1-pro-preview",
        "qwen/qwen3.5-397b-a17b",
        "deepseek/deepseek-v3.2",
    ],
    "cheap": [
        "deepseek/deepseek-v4.1-flash-1017",
        "z-ai/glm-5.3-flash",
        "openai/gpt-oss-120b",
        "anthropic/claude-haiku-4.5",
        "openai/gpt-5.4-mini",
        "google/gemini-3-flash-preview",
        "qwen/qwen3-coder",
        "qwen/qwen3-coder-next",
    ],
}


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


def extract_configured_models(config_path: Path) -> list[tuple[str, str]]:
    """Return list of (config_key_path, model_id) tuples from opencode.jsonc.

    Raises FileNotFoundError if the config file does not exist.
    Raises json.JSONDecodeError if the config is malformed.
    """
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found at: {config_path}")

    raw = config_path.read_text(encoding="utf-8")
    cfg = json.loads(strip_jsonc(raw))
    found: list[tuple[str, str]] = []

    for top_key in ("model", "small_model"):
        val = cfg.get(top_key)
        if isinstance(val, str) and val.strip():
            found.append((top_key, val.strip()))

    agents = cfg.get("agent")
    if isinstance(agents, dict):
        for agent_name, agent_cfg in agents.items():
            if isinstance(agent_cfg, dict) and not agent_cfg.get("disable", False):
                m = agent_cfg.get("model")
                if isinstance(m, str) and m.strip():
                    found.append((f"agent.{agent_name}.model", m.strip()))

    return found


def deep_merge(base: dict, overlay: dict) -> dict:
    """Recursively merge overlay dict into base dict. Overlay values take precedence."""
    merged = dict(base)
    for key, value in overlay.items():
        if isinstance(merged.get(key), dict) and isinstance(value, dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def backup_file(file_path: Path) -> Path:
    """
    Create a timestamped backup of file_path in the same directory.
    
    Returns the backup file path.
    Raises FileNotFoundError if file_path does not exist.
    """
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = file_path.parent / f"{file_path.stem}.{timestamp}.bak"
    shutil.copy2(file_path, backup_path)
    return backup_path


def _isolated_env(home: Path) -> dict:
    """Create an environment dict with XDG dirs isolated to home."""
    env = os.environ.copy()
    env.update({
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_STATE_HOME": str(home / ".local" / "state"),
    })
    return env


def validate_config_with_opencode_cli(config_text: str) -> tuple[bool, str]:
    """
    Validate JSONC with the installed opencode CLI.
    
    Returns: (is_valid, detail_message)
    - If CLI is not available, returns (True, "opencode CLI unavailable; skipped validation")
    - If valid, returns (True, "valid")
    - If invalid, returns (False, error_detail)
    """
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
            env=_isolated_env(home),
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()
            return False, detail
    
    return True, "valid"


def validate_candidates(override_file: Path) -> tuple[bool, str]:
    """
    Validate candidate override file (permissive JSON).
    
    Checks:
    - File exists and is readable
    - Parses as valid JSON
    - If "models" key exists, it's a list of strings
    
    Returns: (is_valid, detail_message)
    """
    if not override_file.exists():
        return False, f"File not found: {override_file}"
    
    try:
        text = override_file.read_text(encoding="utf-8")
        data = json.loads(strip_jsonc(text))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        return False, f"JSON parse error: {exc}"
    
    if not isinstance(data, dict):
        return False, "Root must be a JSON object"
    
    # Permissive: allow any keys; only validate "models" if present
    if "models" in data:
        models = data["models"]
        if not isinstance(models, list):
            return False, "'models' key must be a list"
        for idx, item in enumerate(models):
            if not isinstance(item, str):
                return False, f"'models[{idx}]' must be a string, got {type(item).__name__}"
    
    return True, "valid"
