---
description: Resume work from .handoff.md without cold-start codebase exploration
---
Resume the active task from `.handoff.md` in the repository root with minimal token overhead.

### Startup & Execution Protocol (Execute in Order)
1. **Read Handoff State:** Read `.handoff.md` (and `SPEC.md` only if it exists and is referenced in `.handoff.md`). If `.handoff.md` does not exist, stop and ask the user what task to start.
2. **Verify Workspace:** Run `git status -s` to confirm the working tree matches `.handoff.md`.
3. **Targeted Direct Reads Only:** Read **only** the exact file paths and line ranges listed under `## Active File Map` in `.handoff.md`.
   - **DO NOT** spawn `@explore` or `@general` sub-agents to scan the repository.
   - **DO NOT** read unrelated files unless a test failure explicitly points to them.
4. **Execute Immediate Next Step:** Perform the concrete action listed under `## Immediate Next Step` directly in this main session, run its verification command, and report exact pass/fail results.

### Session Guardrails
- Execute edits directly in this main session to preserve prompt cache warmth—do not delegate edits or reviews to `@general` sub-agents.
- Complete **up to two milestones or discrete fixes** per session. Once both pass tests (or if this session reaches **~40 assistant turns**), stop and remind the user to run `/handoff` before starting the next pair of features.