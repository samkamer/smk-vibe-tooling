#!/usr/bin/env bash
set -euo pipefail

CMD_DIR="$HOME/.config/opencode/commands"
BACKUP_DIR="$CMD_DIR/backups"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
FILES=("handoff.md" "resume.md" "handoff-auto.md" "resume-auto.md")

mkdir -p "$CMD_DIR"
chmod 755 "$HOME/.config/opencode" "$CMD_DIR"

backed_up=0
for fname in "${FILES[@]}"; do
  if [ -f "$CMD_DIR/$fname" ]; then
    mkdir -p "$BACKUP_DIR"
    chmod 755 "$BACKUP_DIR"
    cp -p "$CMD_DIR/$fname" "$BACKUP_DIR/${fname}.${TIMESTAMP}.bak"
    echo "Backed up: $CMD_DIR/$fname -> $BACKUP_DIR/${fname}.${TIMESTAMP}.bak"
    backed_up=$((backed_up + 1))
  fi
done

if [ "$backed_up" -eq 0 ]; then
  echo "No existing handoff/resume command files found; skipping backup."
fi

cat <<'EOF' > "$CMD_DIR/handoff.md"
---
description: Write a high-density, state-aware .handoff.md with an explicit Active File Map and exit cleanly
---
Generate a concise, high-density handoff file at `.handoff.md` in the repository root so a fresh session can resume immediately without re-exploring the codebase.

### Strict Rules
1. **Budget:** Keep `.handoff.md` under **350 words** (≤ 450 tokens). No prose fluff, no greetings, no pasted source code blocks.
2. **Introspect First:** Run `git status -s` and `git diff --stat` (plus the last test command output if applicable) to verify exact modified files and test status before writing.
3. **Reference by Path, Never Inline:** Refer to existing project docs (such as `SPEC.md` or `AGENTS.md`, only if present) and code files by exact path and line ranges—never copy their contents into `.handoff.md`.
4. **Explicit Active File Map:** List every file modified in this session and every file needed for the immediate next step with `path:start-end` line numbers and key function/class names so the next session reads them directly without spawning `@explore`.

### Required `.handoff.md` Structure
Write `.handoff.md` using these exact Markdown sections:

    # Session Handoff

    ## Goal & Current Milestone
    - Active goal/milestone: <feature/task name, plus SPEC.md section path only if SPEC.md exists>
    - Status: <PASSING | FAILING | IN_PROGRESS> (`<exact test or verification command, or "none">`)

    ## Completed in This Session
    - <bullet list of concrete changes + commit hash if committed>

    ## Active File Map (Read Directly on Resume)
    - `path/to/file.ext:10-85` — <key functions/classes & role>
    - `tests/test_file.ext:1-60` — <test coverage or next-step target>

    ## Decisions, Constraints & Gotchas
    - <non-obvious edge cases, environment constraints, or failed approaches not to repeat>

    ## Immediate Next Step
    1. <single concrete action to execute first>
    2. <verification command to run>

After writing `.handoff.md`, confirm it is untracked (`git status -s`), output a 2-line confirmation with the path `.handoff.md`, and stop—do not start new implementation work.
EOF

cat <<'EOF' > "$CMD_DIR/resume.md"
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
- Complete **one milestone or discrete fix** per session. Once it passes tests (or if this session reaches **~40 assistant turns**), stop and remind the user to run `/handoff` before starting the next feature.
EOF

cat <<'EOF' > "$CMD_DIR/handoff-auto.md"
---
description: Write a complexity-tagged .handoff.md optimized for openrouter/auto-code routing
---
Generate a concise, high-density handoff file at `.handoff.md` in the repository root tailored for `openrouter/auto` / `openrouter/auto-code` dynamic model routing.

### Strict Rules
1. **Budget:** Keep `.handoff.md` under **350 words** (≤ 450 tokens). No prose fluff, no greetings, no pasted source code blocks.
2. **Introspect First:** Run `git status -s` and `git diff --stat` to verify exact modified files and current test state before writing.
3. **Classify Next-Step Complexity:** Tag `## Routing Hint` as either:
   - `ROUTINE` — single-file edit, straightforward CLI/script logic, test addition, or deterministic bug fix (allows fast/low-cost auto-routing without deep reasoning).
   - `COMPLEX` — multi-file refactor, concurrency/state-machine logic, tricky failing test diagnosis, or architectural change (signals `auto-router` to select a high-capability reasoning model).
4. **Reference by Path, Never Inline:** Refer to existing project docs (such as `SPEC.md` or `AGENTS.md`, only if present) and code files by exact path and line ranges—never copy their contents into `.handoff.md`.
5. **Explicit Active File Map:** Provide exact `path:start-end` line ranges and symbol names so `/resume-auto` reads them directly without `@explore` sub-agent overhead.

### Required `.handoff.md` Structure
Write `.handoff.md` using these exact Markdown sections:

    # Session Handoff

    ## Routing Hint
    - Tier: <ROUTINE | COMPLEX>
    - Reason: <one-line justification based on immediate next step>

    ## Goal & Current Milestone
    - Active goal/milestone: <feature/task name, plus SPEC.md section path only if SPEC.md exists>
    - Status: <PASSING | FAILING | IN_PROGRESS> (`<exact test or verification command, or "none">`)

    ## Completed in This Session
    - <bullet list of concrete changes + commit hash if committed>

    ## Active File Map (Read Directly on Resume)
    - `path/to/file.ext:10-85` — <key functions/classes & role>
    - `tests/test_file.ext:1-60` — <test coverage or next-step target>

    ## Decisions, Constraints & Gotchas
    - <non-obvious edge cases, environment constraints, or failed approaches not to repeat>

    ## Immediate Next Step
    1. <single concrete action to execute first>
    2. <verification command to run>

After writing `.handoff.md`, confirm it is untracked (`git status -s`), output a 2-line confirmation with the path `.handoff.md` and chosen `Routing Hint` tier, and stop.
EOF

cat <<'EOF' > "$CMD_DIR/resume-auto.md"
---
description: Resume from .handoff.md using Routing Hint complexity calibration and zero cold-start exploration
---
Resume the active task from `.handoff.md` in the repository root, calibrating reasoning depth to the `## Routing Hint` tier so `openrouter/auto` / `openrouter/auto-code` avoids unnecessary reasoning-token bloat.

### Startup & Execution Protocol (Execute in Order)
1. **Read Handoff State & Routing Tier:** Read `.handoff.md` (and `SPEC.md` only if it exists and is referenced in `.handoff.md`). If `.handoff.md` does not exist, stop and ask the user what task to start. Check `## Routing Hint` (`ROUTINE` vs. `COMPLEX`):
   - If **`ROUTINE`**: Keep responses terse, skip extended deliberation, and execute straightforward edits and test runs directly.
   - If **`COMPLEX`**: Carefully verify edge cases and invariants across the mapped files before editing.
2. **Verify Workspace:** Run `git status -s` to confirm the working tree matches `.handoff.md`.
3. **Targeted Direct Reads Only:** Read **only** the exact file paths and line ranges listed under `## Active File Map` in `.handoff.md`.
   - **DO NOT** spawn `@explore` or `@general` sub-agents to scan the repository.
   - **DO NOT** read unrelated files unless a test failure explicitly points to them.
4. **Execute Immediate Next Step:** Perform the concrete action listed under `## Immediate Next Step` directly in this main session, run its verification command, and report exact pass/fail results.

### Session Guardrails
- Execute edits directly in this main session—never spawn `@general` sub-agents for edits or reviews (each sub-agent resets cache context and triggers independent `auto-router` calls).
- Complete **one milestone or discrete fix** per session. Once it passes tests (or if this session reaches **~40 assistant turns**), stop and remind the user to run `/handoff-auto` before starting the next feature.
EOF

chmod 644 "$CMD_DIR/handoff.md" \
          "$CMD_DIR/resume.md" \
          "$CMD_DIR/handoff-auto.md" \
          "$CMD_DIR/resume-auto.md"

ls -la "$CMD_DIR"