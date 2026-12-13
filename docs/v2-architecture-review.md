# v2 Architecture Review

- **Phase:** `v2 transition`
- **Trigger:** OpenCode v2 compatibility work (gates implementation of M2)
- **Status:** approved; M2 not started
- **Scope:** toolkit architecture, layering, language choice, backport and lifecycle policy

## 1. Context

The toolkit grew from a set of standalone scripts into a process-composed setup
flow. OpenCode v2 forced a compatibility split:

- `release/1.x` (v1.3.0, released): OpenCode v1 only; on v2, read-only and
  `--dry-run` are allowed, real writes are blocked, and users are told to upgrade.
- `main` (2.0.0, unreleased): OpenCode v2-native while remaining compatible with
  OpenCode v1.19.6+.

The architectural goal is a pyramid: each capability is independently runnable
for expert users, higher layers compose lower layers, and no logic is duplicated.
That goal is sound but is not consistently met today.

## 2. Current-state evidence

**What works**
- `setup-vibe.sh` composes `recommend-models.py`, `guard-project.py`,
  `setup-model-choices.sh`, and `global-handoff-setup.sh`.
- `setup-model-choices.sh` delegates to the legacy script.
- `opencode_config.py`, `opencode_sessions.py`, and `toolkit_version.py` are
  genuine shared lower layers, reused by `recommend-models.py` and
  `show-model-setup.py`.

**Where the pyramid breaks**

| Capability | Implementations today | Problem |
| --- | --- | --- |
| Config resolve/validate | `guard.validate_config_text`, `opencode_config.validate_config_with_opencode_cli`, `select...validate_generated_config`, inline in `setup-global`, inline in `setup-vibe` | five copies; no single capability |
| JSONC parse + merge | `opencode_config`, `guard-project`, embedded in `setup-global` | duplicated algorithms |
| Command install | `setup-handoff.sh`, `global-handoff-setup.sh`, `guard.install_commands` | three copies; `setup-vibe` bypasses `setup-handoff.sh` |
| Backup naming | three shell scripts + guard/`opencode_config` | four variants |
| Model extraction | `opencode_config.extract_configured_models` vs local copy in `show-model-setup` | duplicated logic |
| Permission ownership | `guard-project` + `setup-global` template | blurred; GitHub issue #40 |
| Base-layer reuse | `guard-project` does not import `opencode_config` | layering violation |

Root cause: tools are process-composed but not library-composed. Higher layers
call CLIs, then re-implement helpers instead of importing them.

OpenCode v2 probe findings that constrain the design:
- `opencode debug config --pure` was removed (`Unrecognized flag`).
- `debug config` returns a JSON array of configuration **sources** with `info`
  blocks, not a resolved config dict; it is server-backed.
- The v1.3.0 gate correctly blocks writes on v2 and allows dry-run previews.

## 3. Target architecture

Python-first with thin shell wrappers. Python >= 3.10, standard library only.
Windows is explicitly not a goal; snap and tarball remain Linux-first.

```text
vibe_toolkit/
  version.py       # reads VERSION
  config_io.py     # JSONC; v1/v2 resolve + validate; sole owner of debug config
  fsutil.py        # backups, safe writes, atomic replace
  catalogs.py      # model + command catalogs (single sources)
  sessions.py      # read-only SQLite helpers
  guard.py         # permission policy only
  models.py        # model selection/config only
  commands.py      # command installation (--local/--global)
  setup.py         # setup-vibe orchestration
```

Layers:
- **L0:** shared libraries above; no imports from L1/L2.
- **L1:** independently runnable capabilities; imports only L0.
- **L2:** composers (`setup-model-choices`, `setup-vibe`); orchestration only.

Public L1 filenames are preserved as thin wrappers so expert workflows and
snap/tarball entrypoints stay stable: `recommend-models.py`, `guard-project.py`,
`show-model-setup.py`, `active_compute_time.py`, `compare_opencode_runs.py`,
`select-openrouter-models-optimized-for-cost.py`, `setup-model-choices.sh`,
`setup-handoff.sh`, `global-handoff-setup.sh`, `setup-vibe.sh`.

## 4. Hard contract (CI-enforced)

- L0 imports nothing from L1/L2; L1 imports only L0; L2 composes L1.
- Exactly one implementation of JSONC parse/merge, config resolve/validate,
  backup naming, and the command file list.
- No `opencode debug config` call outside `config_io`.
- One permission owner (`guard`) and one model-config owner (`models`); resolves
  issue #40.
- Public wrapper compatibility tests cover `--help`, `--version`, and exit codes.
- Architecture tests enforce the import graph and forbid duplicate helpers.

## 5. Language decision

Keep Python for logic and orchestration; keep shell only for bootstrap,
packaging, and thin launchers.

- Performance is dominated by network, SQLite, and `opencode` subprocess startup,
  not by shell vs Python. Consolidation and caching matter more than language.
- Python removes the shell/Python duplication, enables Ruff/typing/pytest, and
  makes the hard contract enforceable.
- Bash-only is rejected (JSON, SQLite, HTTP, testing). Node/TypeScript is rejected
  (adds a runtime for no performance need). Go/Rust is rejected (no bottleneck;
  extra toolchain and slower iteration).

## 6. Backport policy (`release/1.x`)

Backport only:
- security, correctness, or data-loss fixes;
- OpenCode-v1 compatibility regressions;
- small, low-risk behavior-preserving fixes.

Never backport:
- the `vibe_toolkit/` package, layering changes, or hard-contract tests;
- the `setup-vibe` Python rewrite;
- catalog/fsutil modules or the architecture review.

Fix v1 bugs in the legacy code directly. Do not cherry-pick refactor commits.

## 7. Lifecycle

- v1 line EOLs when **both** conditions are met, **whichever is later**:
  3 months since v2.0.0 reached snap stable, and two v2 minor releases shipped
  (v2.1, v2.2).
- At EOL: archive `release/1.x`, stop its CI, retire v1 snap/tarball artifacts,
  update docs.
- Snap path: v2.0.0 to `edge`, promote to `stable` after the 2-week soak plus
  green v1/v2 CI matrix and manual smoke. v1 remains available by tarball until EOL.

## 8. M2 execution plan (on `main` only)

- **M2.0** Package skeleton; write this review; bring `--major` and the `VERSION`
  audit from `release/1.x` (not the gate). **Checkpoint for user review.**
- **M2.1** `config_io` v1/v2 resolver; migrate guard/model setup; fix v2 handling.
- **M2.2** Split models vs permissions; single permission owner (#40).
- **M2.3** Consolidate command installation; L1 wrappers.
- **M2.4** Rewrite `setup-vibe` fully in Python; shell becomes a thin wrapper.
- **M2.5** Dockerfile for OpenCode v2; CI matrix real v1.19.6 + latest v2 with
  isolated HOME and `--standalone`; architecture tests.
- **M2.6** Docs/release notes; verify `release/1.x` remains unaffected.

## 9. Risks

- Refactor breadth: migrate wrapper-first, one capability at a time, keep tests
  green at every step.
- Package path changes break tarball/snap: update `build_release_tarball.sh` and
  `snapcraft.yaml`, preserve the `tools/` layout.
- `debug config` is server-backed in v2: one call per operation, cache results,
  use `--standalone` and isolated state in tests.
- Public CLI drift: parity tests on every wrapper.

## 10. Success criteria

- All existing tests pass on `main` and `release/1.x`.
- Architecture tests fail on any duplicated helper, reverse import, or direct
  `debug config` call.
- The five duplicated capabilities have exactly one implementation each.
- v1.19.6 and v2.5.1 both pass the setup/guard/model smoke flow.
