# OpenCode Compatibility

The toolkit major version identifies the OpenCode line it is built for. It does
**not** mean the toolkit only runs on that OpenCode version.

| Toolkit | Target | OpenCode v1.19.6 | OpenCode v2.5.1 |
| --- | --- | --- | --- |
| **1.x** (`release/1.x`) | Stable / OpenCode v1 | Full support | Read-only + `--dry-run` only; writes refused |
| **2.x** (`main`) | OpenCode v2-native, v1-compatible | Full support (degraded new features) | Full support |

- **Minimum OpenCode v1:** 1.19.6.
- **Certified OpenCode v2:** 2.5.1. CI tracks the latest v2 and flags breakage.
  Each release records the certified version.
- **Version source of truth:** the root `VERSION` file, read by `toolkit_version.py`.
  Run `python3 toolkit_version.py` or `--version` on a script to see both versions.

## Detection

Compatibility is decided by `opencode --version` (major `1` vs `2`). Never probe
schema support with `opencode debug config --pure`: that flag was removed in
OpenCode v2.

```bash
python3 toolkit_version.py
# vibe-toolkit 1.3.1 (opencode 1.19.6)
```

## Toolkit 1.x on OpenCode v2

Toolkit 1.x targets OpenCode v1 and emits only v1 configuration. On OpenCode v2:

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
