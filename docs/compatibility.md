# OpenCode Compatibility

The toolkit major version identifies the OpenCode line it is built for. It does
**not** mean the toolkit only runs on that OpenCode version.

| Toolkit | Target | OpenCode v1.19.6 | OpenCode v2.5.1 |
| --- | --- | --- | --- |
| **1.x** (`release/1.x`) | EOL — last release v1.3.1 / OpenCode v1 | Full support (frozen) | Read-only + `--dry-run` only; writes refused |
| **2.x** (`main` / `release/2.1`) | OpenCode v2-native, v1-compatible | Full support (degraded new features) | Full support |

- **Minimum OpenCode v1:** 1.19.6.
- **Certified OpenCode v2:** 2.5.1. CI tracks the latest v2 and flags breakage.
  Each release records the certified version.
- **Version source of truth:** the root `VERSION` file, read by `toolkit_version.py`.
  Run `python3 toolkit_version.py` or `--version` on a script to see both versions.

## Release lifecycle and support

- **Active (`main`):** latest release line receives features and fixes. Breaking
  changes ship only in a major release.
- **Maintenance (`release/2.1`):** the `2.1.x` line (final maintenance tag
  `v2.1.3`) receives **critical backports only**: security, data loss/corruption,
  installer/upgrade blockers on supported platforms or OpenCode versions, and
  severe core regressions. No features, renames, refactors, docs, or cleanup
  changes are backported. Fix on `main` first when applicable, cherry-pick to
  `release/2.1` via a PR, run full tests/CI, tag a patch release, and never
  merge the maintenance branch back into `main`. Critical fixes are supported
  through `v3.0.0` plus a 90-day stabilization window; the final EOL date is
  recorded in the `v3.0.0` release notes.
- **Short-lived bridge:** `2.2.0` contains only the additive `vibe` dispatcher;
  old commands remain available in it. It has no maintenance branch and is EOL
  at `v3.0.0`.
- **Breaking cleanup (`v3.0.0`):** breaking changes ship in the next major
  release, developed through `v3.0.0-rc.N` release candidates and finalized as
  `v3.0.0`; see the repository-only `docs/plans/v3-cleanup-plan.md`.
- **EOL lines:** `1.x` (`release/1.x`) is frozen at `v1.3.1`; `2.0.x`
  (`release/2.0.2`) is frozen. The historical `release/2.1.0` branch is retained
  at `v2.1.0`; use `release/2.1` for 2.1.x maintenance. Tags and release
  artifacts remain immutable; users should migrate to `2.1.x` (OpenCode v1
  compatibility) or `v3.0.0`.

Status as of 2026-12-29 (planned releases marked):

| Line | Branch | Status | Notes |
| --- | --- | --- | --- |
| 1.x | `release/1.x` | EOL | Last release v1.3.1; frozen |
| 2.0.x | `release/2.0.2` | EOL | Frozen; migrate to 2.1.x |
| 2.1.x | `release/2.1` | Maintenance (final tag `v2.1.3` released) | Critical backports only |
| 2.2.0 | — | Short-lived bridge (2.2.0 released) | Additive `vibe` only; EOL at `v3.0.0` |
| v3.0.0+ | `main` | Planned | Breaking cleanup via `v3.0.0-rc.N` |

## Detection

Compatibility is decided by `opencode --version` (major `1` vs `2`). Never probe
schema support with `opencode debug config --pure`: that flag was removed in
OpenCode v2.

```bash
python3 toolkit_version.py
# vibe-toolkit 2.2.0 (opencode 2.5.1)
```

## Toolkit 1.x on OpenCode v2

Toolkit 1.x is EOL (frozen at v1.3.1); this section documents existing installs.
It targets OpenCode v1 and emits only v1 configuration. On OpenCode v2:

- Read-only tools (model listing, session/database readers) and `--dry-run`
  previews are allowed.
- Real writes are blocked before any file is modified, with a message directing
  the user to upgrade to toolkit 2.x.
- `--pure` validation is skipped because OpenCode v2 does not support it.

## Toolkit 2.x on OpenCode v1

Toolkit 2.x keeps full parity for existing setup, guard, and model tools on
OpenCode v1 by emitting the v1 `permission`/`agent` schema. Only **new,
v2-only capabilities** are unavailable on v1; each one warns clearly and is
skipped rather than failing silently.

Examples of v2-only capabilities and their v1 behavior:

| Capability | OpenCode v1 behavior |
| --- | --- |
| Ordered `permissions` with policies | Emit v1 `permission`; warn that policies are unavailable |
| Per-agent permission rules | Emit v1 agent `permission`; warn on unsupported fields |
| Managed / enterprise policies | Warn and skip |
| Shared service / pairing / SDK | Warn and skip |

## Configuration commands

| Operation | OpenCode v1 | OpenCode v2 |
| --- | --- | --- |
| Resolve config | `debug config --pure` → object | `debug config --standalone` → source list |
| Permission schema | `permission`, `bash`, `task` | `permissions`, `shell`, `subagent` |
| Agent schema | `agent`, `mode`, `disable` | `agents`, `disabled` |
| External directory default | asks | allows unless a rule is added |

Tests and CI must use an isolated `HOME`/`XDG_*` and `--standalone` for v2 so
the shared background service and the user's real config/database are not used.
