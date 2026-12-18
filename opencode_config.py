"""
Compatibility shim for shared config helpers moved into ``vibe_toolkit``.

The canonical owners are:
  - ``vibe_toolkit.catalogs``: ``CANDIDATE_MODELS``, ``MODEL_TIERS``
  - ``vibe_toolkit.config_io``: JSONC parsing, paths, config validation
  - ``vibe_toolkit.models``: configured-model extraction and candidate validation
  - ``vibe_toolkit.fsutil``: file backup primitives
"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from vibe_toolkit.catalogs import CANDIDATE_MODELS, MODEL_TIERS  # noqa: E402,F401
from vibe_toolkit.config_io import (  # noqa: E402,F401
    config_home,
    deep_merge,
    get_opencode_config_home,
    get_opencode_home,
    strip_jsonc,
    validate_config_text,
)
from vibe_toolkit.fsutil import backup_file as _backup_file  # noqa: E402
from vibe_toolkit.models import (  # noqa: E402,F401
    configured_model_entries,
    extract_configured_models,
    validate_candidates,
)

__all__ = [
    "CANDIDATE_MODELS",
    "MODEL_TIERS",
    "backup_file",
    "config_home",
    "configured_model_entries",
    "deep_merge",
    "extract_configured_models",
    "get_opencode_config_home",
    "get_opencode_home",
    "strip_jsonc",
    "validate_candidates",
    "validate_config_with_opencode_cli",
]


def backup_file(file_path: Path) -> Path:
    """Create a timestamped backup in the source file's directory."""
    return _backup_file(file_path, backup_dir=file_path.parent)


def validate_config_with_opencode_cli(config_text: str) -> tuple[bool, str]:
    """Validate JSONC with the installed OpenCode CLI; missing CLI is skipped."""
    return validate_config_text(config_text)
