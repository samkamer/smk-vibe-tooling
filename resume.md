---
description: Resume work from .handoff.md without cold-start codebase exploration
---
Resume the active task from `.handoff.md` in the repository root with minimal token overhead.

### Startup & Execution Protocol (Execute in Order)
1. **Read Handoff State:** Read `.handoff.md` (and `SPEC.md` only if it exists and is referenced in `.handoff.md`). If `.handoff.md` does not exist, stop and ask the user what task to start.
2. **Apply Access Constraints:** Read `## Access & Environment Constraints` (and `docs/agent-policy.md` if referenced; match `policy_version: 2`). Do not read, write, or execute outside the workspace unless explicitly approved. Before asking, state the absolute path/command, read vs write, why the workspace cannot satisfy it, the scope, and the local alternative you rejected. If the section is missing, default to `external_directory: ask`; deny `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.config`, `~/.local/share`, other repositories, `/etc`, `/var`, and `sudo`; allow only system tools for read/execute; sub-agents inherit these rules with `explore` read-only.
3. **Verify Workspace:** Run `git status -s` to confirm the working tree matches `.handoff.md`.
4. **Targeted Direct Reads Only:** Read **only** the exact file paths and line ranges listed under `## Active File Map` in `.handoff.md`.
   - **DO NOT** spawn `@explore` or `@general` sub-agents to scan the repository.
   - **DO NOT** read unrelated files unless a test failure explicitly points to them.
5. **Wiki References on Demand:** If the handoff includes wiki-impact pointers, read only `wiki/index.md` and the referenced linked pages/diffs relevant to the active task. Never glob or dump the whole `wiki/` tree, never add `wiki/` to always-loaded instructions, and never rewrite wiki pages automatically.
6. **Execute Immediate Next Step:** Perform the concrete action listed under `## Immediate Next Step` directly in this main session, run its verification command, and report exact pass/fail results.

### Session Guardrails
- Execute edits directly in this main session to preserve prompt cache warmth—do not delegate edits or reviews to `@general` sub-agents.
- Complete **up to two milestones or discrete fixes** per session. Once both pass tests (or if this session reaches **~40 assistant turns**), stop and remind the user to run `/handoff` before starting the next pair of features.
