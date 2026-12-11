# Agent Access & Environment Policy

policy_version: 2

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

Core invariant: automation may TIGHTEN guarantees; any LOOSENING (removing a
check, skipping a review, loosening a permission, disabling a gate) requires
explicit human approval.

The full project-agnostic engineering-practices and HITL doctrine is written to
`docs/engineering-practices.md` (kept out of always-loaded context). Use
`/adopt-best-practices` for project-specific recommendations.
