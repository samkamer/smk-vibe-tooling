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
    CommandSpec(
        "review-design.md",
        "Review a design proposal for assumptions, failure modes, spec deviations, and test gaps",
    ),
    CommandSpec(
        "review-code.md",
        "Review code changes for assumptions, failure modes, spec deviations, and test gaps",
    ),
    CommandSpec(
        "ux-review.md",
        "Evidence-required UX review covering accessibility, states, copy/i18n, consent, and docs",
    ),
)

COMMAND_FILES: tuple[str, ...] = tuple(spec.filename for spec in COMMAND_CATALOG)

# Documented OpenCode built-in slash command names used for collision checks when
# the runtime cannot enumerate its own command set. Names only: descriptions are
# version-dependent and are not asserted by the toolkit.
DOCUMENTED_OPENCODE_BUILTIN_COMMANDS: tuple[str, ...] = (
    "help",
    "init",
    "models",
    "undo",
    "redo",
    "share",
    "new",
    "sessions",
    "compact",
    "details",
    "editor",
    "exit",
    "theme",
    "thinking",
    "connect",
)
