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
6. **Carry Access Constraints:** Include the `## Access & Environment Constraints` section, summarized from `docs/agent-policy.md` if present (workspace root, allowed `.scratch/` dirs, external-access protocol, denied secrets, system-tool rules, sub-agent limits, `policy_version`). If no policy doc exists, use the defaults shown below.
7. **Wiki-impact pointers (conditional):** If `wiki/index.md` exists, read only the index and the relevant linked pages/diffs. Include the `## Wiki Impact` section with relevant page IDs and proposed updates. Never edit wiki pages automatically during handoff, never glob or load the whole `wiki/` tree, and never add `wiki/` to always-loaded instructions.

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

After writing `.handoff.md`, confirm it is not tracked by Git (`git ls-files --error-unmatch .handoff.md` should fail; `git status -s --ignored .handoff.md` shows `??` or `!!`), output a 2-line confirmation with the path `.handoff.md` and chosen `Routing Hint` tier, and stop.