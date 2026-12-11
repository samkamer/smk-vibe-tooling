# Agent Access & Environment Policy

policy_version: 1

This policy is loaded through the project's `instructions` setting.

## Workspace boundary
- Treat the project root as the trust boundary. Do not read, write, or execute
  against paths outside it without explicit user approval.
- Before any external access, state the absolute path/command, read vs write,
  why the workspace cannot satisfy it, the scope/duration, and the local
  alternative you rejected. Only then request approval.
- OpenCode enforces the boundary: V1 sets `external_directory: ask`; V2 denies
  outside access and re-allows only the toolkit directory and the live
  `~/.local/share/opencode/opencode.db*` database.
- Never access `~/.ssh`, `~/.aws`, `~/.gnupg`, `~/.config`, `~/.local/share`,
  other repositories, `/etc`, or `/var` without approval (secrets stay denied).

## Scratch and caches
- Use only `.scratch/tmp`, `.scratch/cache`, `.scratch/toolchains`, and
  `.scratch/logs` for disposable files, caches, and local toolchains.
- Redirect tool caches into `.scratch/cache` where possible, e.g.
  `XDG_CACHE_HOME`, `PIP_CACHE_DIR`, `UV_CACHE_DIR`, `NPM_CONFIG_CACHE`,
  `CARGO_HOME`, `GOMODCACHE`, `MISE_DATA_DIR`.
- Do not commit `.scratch/` contents.

## System tools and toolchains
- Read/execute system-installed tools needed for build, test, and lint
  (for example `python3`, `node`, `git`, `rg`, `make`, compilers).
- Do not install packages globally, modify shell startup files, or edit the
  global OpenCode configuration without explicit approval.
- `sudo` is denied, including `env sudo`, `command sudo`, and absolute paths.
- Prefer project-local pinned toolchains under `.scratch/toolchains` only when
  version compatibility requires it.

## Sub-agents
- Sub-agents inherit these constraints; do not delegate an external-access
  decision to a sub-agent.
- Keep `explore` read-only: its shell/bash is denied. Do not let sub-agents
  edit or launch further sub-agents without approval.

## Engineering Practices & Human-in-the-Loop

This section is project-agnostic. It defines minimum guarantees and where a
human must be in the loop. Language- or stack-specific tools and owners are
proposed per project by `/adopt-best-practices`; they are not hardcoded here.

How this is enforced: this document is loaded via `instructions` (instructed
behavior). Runtime/sandbox constraints live in the `permission`/`permissions`
block. Human merge/tag gates are enforced by the platform's branch-protection
rules and CODEOWNERS (see "Recommended platform settings").

### Core invariant
Automation may TIGHTEN guarantees; any LOOSENING (removing a check, skipping a
review, loosening a permission, disabling a gate) requires explicit human approval.

### Automated guarantees (must pass)
- Change discipline: small single-purpose changes; meaningful commits; PR flow;
  linear/protected default branch.
- Build and tests pass before merge.
- Lint/format/type-or-static analysis pass in CI (tool chosen per project).
- Behavior changes carry tests; a coverage expectation is defined.
- Reproducible builds: pinned dependencies/lockfiles; checksummed release artifacts.
- Secret scanning and dependency-vulnerability review; no secrets in version control.
- Packaging verified: the distributable installs/starts.
- Idempotent, safe re-runs (no spurious diffs/backups).
- Docs-as-code: usage docs, CHANGELOG, decision records, deprecation policy.
- Safe defaults: least privilege; external access asked/denied; destructive
  actions preview by default; overwrites backed up.

### Human-in-the-loop checkpoints
Who approves is defined by the project's branch-protection rules and CODEOWNERS,
not hardcoded here.
- Merge approval (a human reviews the diff before merge).
- Release approval (a human signs off before tagging/publishing).
- Destructive/irreversible operations (force-push, deletion, migrations,
  global-config writes, spend over a threshold).
- Weakening safety (ties to the core invariant).
- Architecture / API-contract / deprecation decisions.
- Cost/quality tradeoffs (model/tier/selection strategy).
- Ambiguity: stop and ask; no silent scope creep.
- External data / privacy / retention decisions.
- Incident and rollback sign-off.
- Session-handoff QA: a human confirms `/handoff` and `/resume` match workspace state.

### Recommended platform settings (manual; not enforceable in-repo)
- Require an approving review and passing status checks before merge.
- Require linear history; block force-push and deletion on the default branch.
- Protect release tags; require human sign-off before publishing.
- Use CODEOWNERS for sensitive paths and require code-owner review.
