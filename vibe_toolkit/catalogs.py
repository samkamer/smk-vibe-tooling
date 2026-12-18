"""Model and command catalogs.

The command catalog is the single source of toolkit slash-command templates.
Adding a command is an additive catalog entry, not a change to each setup path.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

TOOLKIT_DIR = Path(__file__).resolve().parent.parent

CANDIDATE_MODELS: list[str] = [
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

MODEL_TIERS: dict[str, list[str]] = {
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
