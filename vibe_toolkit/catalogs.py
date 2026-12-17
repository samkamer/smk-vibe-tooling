"""Model and command catalogs.

The command catalog is the single source of toolkit slash-command templates.
Adding a command is an additive catalog entry, not a change to each setup path.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

TOOLKIT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class CommandSpec:
    filename: str
    description: str

    @property
    def name(self) -> str:
        return Path(self.filename).stem


COMMAND_CATALOG: tuple[CommandSpec, ...] = (
    CommandSpec(
        "handoff.md",
        "Write a high-density, state-aware .handoff.md with an explicit Active File Map and exit cleanly",
    ),
    CommandSpec(
        "resume.md",
        "Resume work from .handoff.md without cold-start codebase exploration",
    ),
    CommandSpec(
        "handoff-auto.md",
        "Write a complexity-tagged .handoff.md optimized for openrouter/auto-code routing",
    ),
    CommandSpec(
        "resume-auto.md",
        "Resume from .handoff.md using Routing Hint complexity calibration and zero cold-start exploration",
    ),
    CommandSpec(
        "guard-project.md",
        "Initialize or refresh project agent guardrails (.scratch, permissions, policy)",
    ),
    CommandSpec(
        "adopt-best-practices.md",
        "Recommend project-specific SWE best practices + human-in-the-loop gates, then (with approval) file issues",
    ),
)

COMMAND_FILES: tuple[str, ...] = tuple(spec.filename for spec in COMMAND_CATALOG)

# Documented OpenCode built-in slash commands used for collision checks when the
# runtime cannot enumerate its own command set.
DOCUMENTED_OPENCODE_BUILTIN_COMMANDS: dict[str, str] = {
    "help": "Show help",
    "init": "Create or update project agent instructions",
    "models": "List or switch models",
    "undo": "Undo the last message",
    "redo": "Redo the last undone message",
    "share": "Share the current session",
    "new": "Start a new session",
    "sessions": "List sessions",
    "compact": "Compact the session context",
    "details": "Toggle tool details",
    "editor": "Open the external editor",
    "exit": "Exit OpenCode",
    "theme": "Change the UI theme",
    "thinking": "Toggle thinking blocks",
    "connect": "Connect a provider or account",
}
