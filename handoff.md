---
description: Write a high-density, state-aware .handoff.md with an explicit Active File Map and exit cleanly
---
Generate a concise, high-density handoff file at `.handoff.md` in the repository root so a fresh session can resume immediately without re-exploring the codebase.

### Strict Rules
1. **Budget:** Keep `.handoff.md` under **350 words** (≤ 450 tokens). No prose fluff, no greetings, no pasted source code blocks.
2. **Introspect First:** Run `git status -s` and `git diff --stat` (plus the last test command output if applicable) to verify exact modified files and test status before writing.
3. **Reference by Path, Never Inline:** Refer to existing project docs (such as `SPEC.md` or `AGENTS.md`, only if present) and code files by exact path and line ranges—never copy their contents into `.handoff.md`.
4. **Explicit Active File Map:** List every file modified in this session and every file needed for the immediate next step with `path:start-end` line numbers and key function/class names so the next session reads them directly without spawning `@explore`.
5. **Carry Access Constraints:** Include the `## Access & Environment Constraints` section, summarized from `docs/agent-policy.md` if present (workspace root, allowed `.scratch/` dirs, external-access protocol, denied secrets, system-tool rules, sub-agent limits, `policy_version`). If no policy doc exists, use the defaults shown below.
6. **Wiki-impact pointers (conditional):** If `wiki/index.md` exists, read only the index and the relevant linked pages/diffs. Include the `## Wiki Impact` section with relevant page IDs and proposed updates. Never edit wiki pages automatically during handoff, never glob or load the whole `wiki/` tree, and never add `wiki/` to always-loaded instructions.

### Required `.handoff.md` Structure
Write `.handoff.md` using these exact Markdown sections:

    # Session Handoff

    ## Goal & Current Milestone
    - Active goal/milestone: <feature/task name, plus SPEC.md section path only if SPEC.md exists>
    - Status: <PASSING | FAILING | IN_PROGRESS> (`<exact test or verification command, or "none">`)

    ## Completed in This Session
    - <bullet list of concrete changes + commit hash if committed>

    ## Access & Environment Constraints
    - Workspace root: <absolute project path> (no read/write/execute outside without approval)
    - External access: before asking state absolute path/command, read vs write, why, scope/duration, and rejected local alternative
    - Allowed scratch: .scratch/{tmp,cache,toolchains,logs}
    - Never: ~/.ssh, ~/.aws, ~/.gnupg, ~/.config, ~/.local/share, other repos, /etc, /var (secrets stay denied)
    - System tools: read/execute allowed; no global installs/sudo or global OpenCode config edits without approval
    - Sub-agents: inherit these rules; explore read-only (no shell), no further sub-agents without approval
    - policy_version: 2

    ## Active File Map (Read Directly on Resume)
    - `path/to/file.ext:10-85` — <key functions/classes & role>
    - `tests/test_file.ext:1-60` — <test coverage or next-step target>

    ## Decisions, Constraints & Gotchas
    - <non-obvious edge cases, environment constraints, or failed approaches not to repeat>

    ## Wiki Impact (optional; only when relevant pages exist)
    - Relevant pages: <REQ-... / US-... IDs, or "none">
    - Proposed updates: <page ID + short proposal only; no automatic edits>

    ## Immediate Next Step
    1. <single concrete action to execute first>
    2. <verification command to run>

After writing `.handoff.md`, confirm it is not tracked by Git (`git ls-files --error-unmatch .handoff.md` should fail; `git status -s --ignored .handoff.md` shows `??` or `!!`), output a 2-line confirmation with the path `.handoff.md`, and stop—do not start new implementation work.