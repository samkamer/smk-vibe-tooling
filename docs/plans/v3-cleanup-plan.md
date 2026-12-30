# Vibe Toolkit Cleanup Plan (2.1.x → 2.2.0 → v3.0.0)

- **Status:** approved plan (revised after rubber-duck review)
- **Scope:** deployment/archive hygiene, naming and CLI consolidation, progressive-disclosure UX, release lifecycle
- **Repository-only:** this plan is not bundled in the release tarball (`scripts/build_release_tarball.sh` uses an explicit docs allowlist).
- **Canonical current-behavior docs:** compatibility/lifecycle facts in
  [`docs/compatibility.md`](../compatibility.md); command catalog and authoring
  contract in [`docs/commands.md`](../commands.md); usage/layout in
  [`docs/user-guide.md`](../user-guide.md); install in
  [`INSTALL_TARBALL.md`](../../INSTALL_TARBALL.md) and
  [`docs/quickstart.md`](../quickstart.md).

## 1. Goal and non-goals

**Goal:** make the deployed toolkit clean, predictable, and easy to learn while
keeping changes small and reviewable: a clean tarball/archive, Vibe Toolkit as
the formal name, one `vibe` CLI with sub-commands, `vtk-*` slash-command
names, and explicit beginner → intermediate → power progression.

**Non-goals / constraints (do not expand):**

- No Windows/PowerShell portability work; Linux and macOS are supported targets.
- No backward-compatibility aliases, deprecation wrappers, or dual command
  names after cutover. Breaking changes are allowed only at the `v3.0.0`
  boundary (plus the already-approved short-lived `2.2.0` bridge).
- No new runtime dependencies; standard-library Python 3.10+ and existing
  shell/Python tooling only. No full architecture/design rewrite.
- No new features, no M3.0 evidence/gate framework, no M4.4 wiki extensions,
  no Snap revival, no opportunistic refactors or formatting.
- Preserve safe zero-argument defaults (`docs/user-guide.md` §Default Behavior):
  local/reversible actions may apply by default; global/destructive changes
  require explicit flags or confirmation; read-only analyzers orient.
- Keep the native CI coverage gate green (92% baseline) and keep every
  milestone independently reviewable and revertable.
- Human approval is required for tagging/publishing releases and freezing/EOLing
  release lines; milestone PRs prepare artifacts, humans perform the release step.

## 2. Formal naming

| Surface | Convention |
| --- | --- |
| Product name | **Vibe Toolkit** (title case in docs and help) |
| Python package (internal) | `vibe_toolkit` |
| Primary CLI | `vibe` with sub-commands |
| Slash commands | `vtk-` prefix, one namespace for all toolkit commands |
| Template files | match installed slash names: `vtk-handoff.md`, `vtk-resume.md`, ... |
| Public launcher | one executable Python launcher `vibe` on Linux/macOS; no `.sh` in the final public interface |

**Target command map (decision record; implemented in C4b/C5):**

| Current entry point | `vibe` target | Notes |
| --- | --- | --- |
| `setup-vibe.sh` | `vibe setup` | beginner entry point; preserve existing flags/defaults |
| `guard-project.py` | `vibe guard` | preserve existing flags unchanged (including `--install-commands`/`--install-wiki`); keep `vibe commands` as separate catalog installer |
| `show-model-setup.py` | `vibe models show` | read-only |
| `setup-model-choices.sh` | `vibe models install` | default local; `--global` supported; `--config` is intentionally removed (document in v3 migration notes) |
| `recommend-models.py` | `vibe models recommend` | default zero-arg report; advanced flags preserved |
| `zdrcompliant-model-search.sh` | `vibe models search` | read-only ZDR search |
| `setup-commands.sh` | `vibe commands` | catalog installer; `--tag handoff [--local\|--global]` replaces handoff wrappers and preserves `--exclude`/git-exclude behavior from `setup-handoff.sh`; `vibe commands --exclude` lives in `vibe_toolkit.commands`, so legacy `setup-commands.sh` also accepts/lists it as additive C4b prep |
| `setup-handoff.sh` / `global-handoff-setup.sh` | `vibe commands --tag handoff [--local\|--global]` | old wrappers removed at cutover; `--exclude` and post-install reporting parity defined in C4a |
| `compare_opencode_runs.py` | `vibe audit compare` | power/telemetry |
| `active_compute_time.py` | `vibe audit compute` | power/telemetry |
| `python3 -m vibe_toolkit.wiki_checks --root .` | `vibe wiki-check` | fixes documented invocation from arbitrary project dirs |
| `toolkit_version.py` | `vibe version` / `vibe --version` | version utility |
| `setup-global-model-choices.sh` | removed | superseded by `vibe models install`; wrapper parsing folded into package in C2b |
| `select-openrouter-models-optimized-for-cost.py` | removed | superseded by recommend + install flow |
| `opencode_config.py` / `opencode_sessions.py` | removed | internal compatibility shims; import `vibe_toolkit.*` directly |

**Slash-command names (C5):** `/vtk-handoff`, `/vtk-resume`, `/vtk-handoff-auto`,
`/vtk-resume-auto`, `/vtk-guard-project`, `/vtk-adopt-best-practices`,
`/vtk-review-design`, `/vtk-review-code`, `/vtk-ux-review`,
`/vtk-analyse-requirements`, `/vtk-build-user-stories`,
`/vtk-build-project-plan`, `/vtk-build-design`.

## 3. Release roadmap and maintenance lines

Version assignment is fixed as follows. **Lifecycle, backport, and EoL policy
are owned solely by [`docs/compatibility.md`](../compatibility.md); this plan
does not duplicate those details.** The cleanup milestones referenced below are
defined in §4.

| Release | Cleanup milestones | Contents / purpose |
| --- | --- | --- |
| **2.1.1** | C0 + C1a | Passing characterization guardrails + tarball hygiene (no CLI change) |
| **2.1.2** | C1b | Archive README links + verify/finalize seeded lifecycle docs |
| **2.1.3** | C3 | Wiki-check documented invocation fix + CI maintenance-branch support; **final 2.1.x maintenance baseline**; `release/2.1` branch created in a human-approved release step |
| **2.2.0** | C4a + C4b | Behavior-preserving wrapper-logic extraction + short-lived **additive** `vibe` bridge; old commands still work, no removals/renames |
| **v3.0.0-rc.N** | C2a, C2b, C2c, C5, C6*, C7, C8 | Breaking cleanup developed as small PRs on `main`; release candidates for dogfooding/visibility |
| **v3.0.0** | all v3 milestones + C9 | Final breaking release after RC exit criteria and release prep |

\* C6 (layout split) is an explicit go/no-go before the first `v3.0.0-rc.N` that
includes breaking packaging changes: include it in `v3.0.0` if retained; if
deferred, remove it from the near-term plan rather than shipping a breaking
layout change in a later 3.x minor.

### Milestone status

Status is a session aid; **git state and passing tests are the source of truth**.
Flip only `[ ]` ↔ `[x]` (same line count, so section line numbers stay stable);
record scope corrections or blockers in `.handoff.md` instead of rewriting
sections mid-milestone.

- [x] C0 — Characterization guardrails
- [x] C1a — Tarball hygiene
- [x] C1b — Archive README and lifecycle docs
- [x] C2a — Remove internal shims and non-command PATH files
- [ ] C2b — Retire deprecated model tools and package model-install core
- [ ] C2c — Move root L1 implementations into package/internal layout
- [x] C3 — Wiki-check invocation + maintenance-branch CI
- [x] C4a — Extract remaining shell-wrapper logic into package
- [x] C4b — Additive `vibe` dispatcher and launcher packaging
- [ ] C5 — Cut over to `vibe` and `vtk-*` slash names
- [ ] C6 — Physical layout split (go/no-go)
- [ ] C7 — Progressive-disclosure help and docs
- [ ] C8 — Snap cleanup or retirement decision
- [ ] C9 — Release preparation and automation (per release)

## 4. Milestones

Each milestone is one small PR/session unless marked otherwise. All milestone
IDs below are cleanup-milestone IDs (`C*`), distinct from the historical
architecture milestones (`M2`, `M3`, `M4`) in
[`docs/v2-architecture-review.md`](../v2-architecture-review.md).

### C0 — Characterization guardrails (included in 2.1.1)

- **Scope:** add **currently passing** characterization tests only: documented
  exit codes/flags/defaults for current entry points, archive doc-link behavior
  as it exists now (including a root-README link audit with explicit expected
  exceptions), and test helpers that isolate temp projects, `HOME`/XDG/
  `SNAP_REAL_HOME`, git repos, and OpenCode databases.
- **Non-goals:** no behavior/package/docs edits; do **not** add failing
  assertions for known defects here (those land with their fixes in C1a/C1b).
- **Likely files:** `tests/test_tooling.py` (or a focused test module/test
  helpers).
- **Acceptance:** added tests pass against current `main`; full `pytest -q`
  green; tests never touch repo/user config or the real OpenCode DB.
- **Parity definition:** for later milestones, “parity” means identical
  filesystem effects, defaults, exit codes, and structured/machine-readable
  output; intentional usage/help/branding text changes are allowed and tested
  explicitly (`vibe` usage strings necessarily differ from old script names).
- **Docs:** none except this plan if a contract needs recording.
- **Rollback:** revert test-only PR.

### C1a — Tarball hygiene (2.1.1)

- **Scope:** make `scripts/build_release_tarball.sh` use an explicit file
  allowlist; exclude `__pycache__`/`*.pyc` and other dev artifacts even when
  present in the working tree; chmod only genuine command scripts (not internal
  modules); make release-notes inclusion systematic/tested instead of a
  hardcoded historical list; add the packaging negative assertions that belong
  with this fix (no caches/dev artifacts, expected file set).
- **Non-goals:** no CLI renames/removals, template relocation, or Snap changes.
- **Likely files:** `scripts/build_release_tarball.sh`, packaging tests,
  `tests/test_tooling.py` archive tests.
- **Acceptance:** freshly built tarball contains only intended files; no
  `__pycache__`; all packaging tests + full suite pass.
- **Docs:** only if the archive layout description needs a factual correction.
- **Rollback:** revert build-script + test PR.

### C1b — Archive README and lifecycle docs (2.1.2)

- **Scope:** resolve archive `README.md` links without bundling internal docs.
  **Decision:** generate/use an archive-specific README variant (explicitly
  rewrite root-relative links such as `INSTALL_TARBALL.md` → `docs/...` and
  omit/convert repository-only links such as `SPEC.md`, `contributors.md`, and
  Snap-on-ice references as appropriate); do not add `docs/plans/` to the
  archive. Extend the archive link test to scan the extracted root README as
  well as `docs/*.md`, with an explicit repository-only allowlist if any is
  retained. Lifecycle/EoL policy is already seeded in `docs/compatibility.md`
  and `docs/v2-architecture-review.md`; verify wording/status vocabulary
  (Active/Maintenance/Bridge/EOL/Planned) and add release-note links only where
  needed.
- **Non-goals:** no code/CLI changes, no new lifecycle policy layer, no Snap
  content cleanup.
- **Likely files:** `scripts/build_release_tarball.sh`, archive README
  generation/README handling, `docs/compatibility.md` (verification only),
  archive link tests.
- **Acceptance:** every non-exempt relative link in the extracted archive
  resolves; lifecycle table/matrix agrees with `docs/compatibility.md`; tests
  pass.
- **Docs:** `docs/compatibility.md` remains canonical; plan/README link to it.
- **Rollback:** revert docs/build-list PR.

### C2a — Remove internal shims and non-command PATH files (v3 scope)

- **Scope:** delete `opencode_config.py` and `opencode_sessions.py`; update
  imports/tests/architecture allowlists to `vibe_toolkit.*`; stop exposing
  internal modules/data in the public command directory: remove internal `.py`
  shims from the chmod-executable set, and record that `VERSION`/
  `candidate_models.example.json` are data files in the `tools/` directory
  (they are already non-executable; final relocation away from PATH is C6).
  Update `docs/user-guide.md` file-role/layout table in this PR.
- **Non-goals:** no behavior changes, no deprecated model-tool removal yet, no
  layout split.
- **Likely files:** root shims, imports in scripts/modules, `vibe_toolkit/*`,
  tests/architecture allowlists, `docs/user-guide.md`, build script executable
  list.
- **Acceptance:** no root shim imports remain; docs no longer describe them as
  current; `vibe` and old commands pass behavior tests; full suite/coverage
  green.
- **Docs:** `docs/user-guide.md` (same PR).
- **Rollback:** revert removal/import PR.

### C2b — Retire deprecated model tools and package model-install core (v3 scope)

- **Scope:** move/verify model-choice install/merge core in `vibe_toolkit`
  package modules (wrapper argument parsing/project-root handling was extracted
  in C4a); update `vibe models install` and the temporary old
  `setup-model-choices.sh` wrapper to call the package directly; delete
  `setup-global-model-choices.sh` and
  `select-openrouter-models-optimized-for-cost.py` in the same PR that removes
  their last callers; update README/CHANGELOG/user-guide/commands.
- **Non-goals:** no `--config` compatibility alias, no new flags/behavior, no
  slash-command rename, no layout move.
- **Likely files:** model modules/scripts, `vibe_toolkit/models.py`/CLI wiring,
  tests, README, docs/user-guide, docs/commands, CHANGELOG notes.
- **Acceptance:** `vibe models install` and old wrapper behavior parity (minus
  documented `--config` removal); removed tools absent from archive/docs/help;
  full suite/coverage green.
- **Docs:** `docs/user-guide.md`, `docs/commands.md`, README entrypoint list,
  CHANGELOG breaking/removal notes for v3.0.0.
- **Rollback:** revert PR (old tools restored from git).

### C2c — Move root L1 implementations into package/internal layout (v3 scope)

- **Scope:** extract the substantive implementation from root scripts
  `recommend-models.py`, `compare_opencode_runs.py`, `show-model-setup.py`,
  `active_compute_time.py`, and `guard-project.py` into `vibe_toolkit` modules
  (or a clearly internal `libexec` area if a module extraction is too large),
  leaving temporary thin old-name wrappers until C5; update imports, architecture
  allowlists/test exceptions (DF1/DF3), layer docs, build allowlist, and tests.
- **Non-goals:** no CLI/behavior/default changes, no layout split (`tools/`
  tree stays for 2.2.0/v3-rc work until C6), no new features.
- **Likely files:** root L1 scripts, `vibe_toolkit/*` new/updated modules,
  tests/architecture tests, docs/user-guide layout table.
- **Acceptance:** package owns the logic; temporary wrappers preserve behavior;
  architecture tests enforce new ownership; full suite/coverage green.
- **Docs:** `docs/user-guide.md` layout/role table if module paths change.
- **Rollback:** revert extraction PR with wrappers restored by revert.

### C3 — Wiki-check invocation + maintenance-branch CI (2.1.3)

- **Scope:** make the documented wiki-check command work from a non-toolkit
  project directory (document `PYTHONPATH=/path/to/toolkit` form; the future
  `vibe wiki-check` arrives in C4b); add a subprocess test from a temp project
  directory; add `release/2.1` to `.github/workflows/ci.yml` push/PR branches
  and document/archive the older `release/2.1.0` branch; prepare 2.1.3 release
  notes (new file; do not edit published `docs/release-notes-2.1.0.md`).
- **Non-goals:** no `vibe` dispatcher yet, no command removals, no tagging by
  the agent.
- **Likely files:** `docs/commands.md`, `docs/user-guide.md`, new
  `docs/release-notes-2.1.3.md` (if part of release prep), tests,
  `.github/workflows/ci.yml`.
- **Acceptance:** documented command succeeds from arbitrary project dir;
  maintenance branch gets CI; tests pass; release artifacts ready for
  human-approved `v2.1.3` tag and `release/2.1` branch.
- **Docs:** `docs/commands.md` and/or `docs/user-guide.md`.
- **Rollback:** revert docs/test/CI PR; branch/tag actions are human-approved.

### C4a — Extract remaining shell-wrapper logic into package (2.2.0 part 1)

- **Scope:** preservation-only extraction of shell-specific behavior needed
  before wrappers can disappear:
  - `setup-handoff.sh`: `--exclude` validation/writing `.git/info/exclude`,
    dry-run message, `ls`/`git status` post-install reporting (decide whether
    `vibe commands` preserves or explicitly replaces this output; record the
    decision and test it);
  - `global-handoff-setup.sh`: global scope forwarding/error behavior;
  - `setup-model-choices.sh`/`setup-global-model-choices.sh`: move wrapper
    argument parsing and git project-root handling into `vibe_toolkit` package
    modules (the underlying merge/install core stays for C2b);
  - `zdrcompliant-model-search.sh`: move its inline Python search into
    `vibe_toolkit` with `--all`/error/exit-code parity.
  Old wrappers call the package implementation; outputs/exit codes unchanged.
- **Non-goals:** no `vibe` dispatcher yet, no renames/removals, no parity
  changes to help/usage strings.
- **Likely files:** shell wrappers, `vibe_toolkit/commands.py`, model/search
  modules, tests.
- **Acceptance:** old wrappers pass behavior parity tests (effects/exit
  codes/structured output as defined in C0); full suite/coverage green.
- **Docs:** only if documented behavior needs correction (not historical
  release notes).
- **Rollback:** revert extraction PR.

### C4b — Additive `vibe` dispatcher and launcher packaging (2.2.0 part 2)

- **Scope:** add one executable Python launcher `vibe` and
  `vibe_toolkit/cli.py` mapping all target sub-commands (section 2) to existing
  implementations (package modules or, until C2b/C2c, existing entry
  implementation code); C2b/C2c later move logic into package ownership without
  changing `vibe` behavior; preserve flags/defaults/exit codes/effects per C0
  parity definition; add parity tests comparing `vibe` with old commands;
  **update packaging/integration for the extensionless launcher**:
  `scripts/build_release_tarball.sh` explicit copy of `vibe`, CI package
  verification/static checks (`py_compile` or equivalent for extensionless
  launcher), architecture tests treating root `vibe` as an allowed public
  entry point, and Docker/`ci_smoke.sh` if needed; document `vibe` as additive
  bridge in README/quickstart/user-guide with precedence guidance (“use `vibe`;
  old commands remain unchanged until v3.0.0”).
- **Non-goals:** no deletion/renaming of old commands or slash commands, no
  template relocation, no `vtk-*` rename, no behavior/default changes, no
  layout move.
- **Likely files:** `vibe` launcher, `vibe_toolkit/cli.py`,
  `scripts/build_release_tarball.sh`, `.github/workflows/ci.yml`, tests, README,
  INSTALL_TARBALL, docs/quickstart, docs/user-guide.
- **Acceptance:** old commands remain fully functional; every `vibe` subcommand
  passes parity tests; archive includes and runs `vibe`; full suite/coverage
  green; 2.2.0 release artifacts ready for human-approved tag.
- **Docs:** additive mentions only; old names remain documented as current plus
  bridge guidance.
- **Rollback:** remove launcher/CLI module, packaging wiring, and tests; old
  commands unaffected.

### C5 — Cut over to `vibe` and `vtk-*` slash names (v3 scope)

- **Scope:** after C2c/C4a/C4b parity, remove old public entry points/wrappers
  (including `.sh` command names) and old root templates; rename root templates
  and catalog entries to `vtk-*.md`; update installers/collision/backup tests;
  update build/CI/tests that reference old paths:
  `.github/workflows/ci.yml` package verification, Dockerfile,
  `.github/scripts/ci_smoke.sh`, architecture tests, `scripts/build_release_tarball.sh`
  allowlist; update README, INSTALL_TARBALL, quickstart, user-guide, commands,
  compatibility, release notes to `vibe` and `/vtk-*`; state breaking changes,
  old project command cleanup, and `--config` removal; update
  `.github/workflows/release.yml` install snippet to `vibe --help`; no
  compatibility aliases.
- **Non-goals:** no behavior/default changes beyond naming/dispatch, no layout
  move, no new features.
- **Likely files:** root wrappers/templates, `vibe_toolkit/catalogs.py`,
  `vibe_toolkit/commands.py`, `vibe_toolkit/setup.py`, CI/Docker/smoke/tests,
  build script, user docs, release workflow.
- **Acceptance:** archive has only `vibe` public CLI entry point; all slash
  commands are `vtk-*`; parity/behavior tests green; CI package/smoke tests use
  new paths; docs no longer reference removed names except migration notes;
  full suite/coverage green.
- **Docs:** all user-facing docs listed above + CHANGELOG breaking section.
- **Rollback:** revert cutover PR; release only after RC dogfooding.

### C6 — Physical layout split (optional go/no-go, v3 scope if adopted)

- **Scope (if adopted):** split deployed tree into `bin/` (public `vibe`
  launcher), `lib/vibe_toolkit/` (package), `share/templates/` (canonical
  templates), `docs/`; one shared toolkit-root helper; update build script,
  Snap organize, install docs (PATH becomes `bin/`), tests, **Dockerfile,
  `.github/workflows/ci.yml` (static/package/smoke paths),
  `.github/scripts/ci_smoke.sh`, and architecture tests**; remove duplicate
  template copies.
- **Non-goals:** no behavior/flag changes, no new abstractions beyond path
  resolution, no Windows support.
- **Decision gate:** decide before first RC; if not adopted, drop from this
  plan rather than moving breaking layout into a 3.x minor.
- **Likely files:** build/snap scripts, launcher/CLI path helper, package, tests,
  docs/INSTALL_TARBALL layout diagrams, Dockerfile, CI workflows/scripts.
- **Acceptance:** fresh extraction works from arbitrary project dir; templates
  resolve from one location; no duplicate templates; CI smoke/package tests pass
  against new paths; packaging/layout tests + full suite/coverage green.
- **Rollback:** revert layout PR (only after go/no-go and before final tag).

### C7 — Progressive-disclosure help and docs (v3 scope)

- **Scope:** tiered `vibe --help` (beginner/intermediate/power), common vs
  advanced options (or `--help-advanced`) for `setup`/`models recommend`/
  `commands`; explicit level table in README; quickstart guidance for
  `/vtk-handoff` vs `/vtk-handoff-auto`; fresh-install upgrade note.
- **Non-goals:** no command/flag semantics changes, no new commands.
- **Likely files:** `vibe_toolkit/cli.py`, help snapshots/tests, README,
  docs/quickstart, docs/user-guide, docs/commands.
- **Acceptance:** help snapshot tests updated; top-level help stays short;
  advanced flags remain discoverable; docs link to canonical contracts; tests
  pass.
- **Docs:** README/quickstart/user-guide/commands.
- **Rollback:** revert help/docs PR.

### C8 — Snap cleanup or retirement decision (v3 scope)

- **Scope:** record and implement a decision:
  - **Retire Snap:** remove/redirect README/INSTALL_SNAP docs and release
    workflow references; update `check_release_version.py` (remove hard
    `snapcraft.yaml` version requirement when Snap is absent), CI static/package
    tests and Snap-specific tests; human-approved changes; no dead snapcraft
    checks.
  - **Keep Snap:** align its file allowlist with the new layout and exclude
    tests/dev docs/internal plans; **remap old per-script Snap apps to the
    `vibe` subcommand launcher/wrappers** (or thin Snap wrappers) since old
    scripts are removed in C5; update docs and tests.
- **Non-goals:** no impact on tarball CLI semantics.
- **Likely files:** `snapcraft.yaml`, `INSTALL_SNAP.md`, `.github/workflows/*`,
  `.github/scripts/check_release_version.py`, README, docs, tests.
- **Acceptance:** decision documented; retired → no Snap release/audit
  dependencies; kept → packaged files are user-facing and Snap apps invoke
  `vibe` correctly; all tests pass.
- **Rollback:** revert decision PR.

### C9 — Release preparation and automation (every release, RC/final)

- **Scope:** release prep and workflow support:
  - version metadata (`VERSION`, snap metadata if active), CHANGELOG/release
    notes **new file per release** (never edit published historical notes),
    and archive allowlist inclusion of release notes;
  - **RC support:** update `.github/scripts/check_release_version.py` and
    `.github/workflows/release.yml` so `v3.0.0-rc.N` tags validate against the
    base `VERSION`/snap version, use a defined RC release-notes filename/policy,
    and publish GitHub prereleases (`prerelease: true`) rather than normal
    releases; final `v3.0.0` uses normal release;
  - release workflow body/install instructions match current CLI (`vibe`) and
    archive layout after C5/C6;
  - CI/coverage verification, package build verification, release workflow smoke
    test;
  - human-approved tag creation, branch creation (`release/2.1`), and
    publication; agents prepare artifacts only.
- **Non-goals:** no feature/refactor bundled into release-prep PR.
- **Likely files:** `VERSION`, `snapcraft.yaml`, `CHANGELOG.md`,
  `docs/release-notes-*.md`, `scripts/build_release_tarball.sh`,
  `.github/workflows/release.yml`, `.github/scripts/check_release_version.py`.
- **Acceptance:** full test suite + coverage gate pass; package build verified;
  RC/final tag audit works; release notes accurately reflect shipped scope;
  human approval recorded.
- **Rollback:** release candidates can be superseded; never re-tag a published
  release.

## 5. Multi-session execution protocol

### 5.1 Milestone dependencies and read sets

Do **not** load this whole plan each session. Load: `.handoff.md` Active File
Map + the current milestone section in §4 + the matching row below + only the
listed contract-doc sections. If a needed fact is missing from that set, stop
and record it in `.handoff.md`/the plan rather than broad-scanning the repo.

| Milestone | Depends on | Read set (beyond this milestone's §4 section) |
| --- | --- | --- |
| C0 | none | §1, §2; current tests and entry points being pinned |
| C1a | C0 | C0 parity/isolation rules; `scripts/build_release_tarball.sh`; archive tests |
| C1b | C1a | §3 milestone status; `docs/compatibility.md`; `README.md`; archive tests |
| C2a | 2.2.0 released / C4a/C4b baseline | §2 target map; `docs/user-guide.md` file-role table; architecture tests |
| C2b | C2a, C4a | §2 target map (`models install` row); C4a model-wrapper extraction; `vibe_toolkit/models.py`; user docs/commands |
| C2c | C2a, C4b | §2 target map; C4b dispatcher wiring; `docs/v2-architecture-review.md` DF1/DF3; architecture tests |
| C3 | C1b | §3 release roadmap; `docs/commands.md` wiki-check section; `docs/user-guide.md`; `.github/workflows/ci.yml` |
| C4a | C0 parity definition | C0 parity definition; §2 target map; shell wrappers and package modules |
| C4b | C4a; C0 parity definition | C0 parity definition; §2 target map + slash names; packaging/CI/test entry paths |
| C5 | C2a, C2b, C2c, C4a, C4b | C0 parity definition; §2 target map + slash names; CI/Docker/smoke/build script; user docs |
| C6 | C5 (go/no-go before first RC) | §2 naming; C5 paths; Dockerfile, CI workflows/smoke, build/snap scripts, install docs |
| C7 | C4b, C5 | §2 naming; `vibe_toolkit/cli.py`; README/quickstart/user-guide/commands |
| C8 | C5; C6 if adopted | §2 naming; `snapcraft.yaml`, `INSTALL_SNAP.md`, `.github/workflows/*`, `check_release_version.py`, tests |
| C9 | Applicable release milestones | §3 roadmap + status; release workflow, `check_release_version.py`, version files, release-notes pattern |

### 5.2 Session rules

1. **One milestone per session** for structural/cutover work (C1a, C1b, C2a,
   C2b, C2c, C3, C4a, C4b, C5, C6, C8); small docs/test milestones may combine
   only if each stays independently reviewable.
2. **Resume via existing `/resume`** from `.handoff.md`. The handoff must name:
   current cleanup milestone ID, this plan heading anchor and current line
   ranges, the §5.1 dependency/read-set row, allowed files, baseline
   verification command, and exact next step. If plan line numbers drift after
   edits, trust the milestone heading and re-read its exact block.
3. **Idempotent restart check:** before editing, inspect `git status`, current
   diff/log, and run `python3 -m pytest -q` (or targeted tests). If the
   milestone is already fully applied/passing, mark it complete in the status
   list instead of reapplying; if partially applied, resume from actual repo
   state, never from the status checkbox alone.
4. **Baseline check before editing:** confirm green starting state; never touch
   real user config/OpenCode DB during tests (use C0 isolation helpers).
5. **Scope discipline:** stay within the milestone's likely files/scope. If a
   change needs another concern (e.g., layout move during CLI cutover), stop and
   split rather than expanding the PR. No opportunistic cleanup.
6. **Verification before handoff:** targeted tests + full
   `python3 -m pytest -q`; coverage gate passes; built tarball contains no
   caches/dev artifacts and archive README/docs links resolve; docs updated only
   where the milestone changes user-visible behavior/docs.
7. **PR/commit title includes cleanup ID**, e.g.
   `refactor(cleanup): C2b retire deprecated model tools`; PR body lists scope,
   non-goals checked, acceptance output, follow-up references.
8. **End via `/handoff`:** update this plan only by flipping the milestone
   status checkbox in §3 (and recording verified scope corrections in the
   handoff); handoff points to the next milestone heading, §5.1 row, and exact
   verification command. GitHub issues/milestones are optional mirrors, not
   primary state (`gh` may be unauthenticated).
9. **Release/RC protocol:** prepare release artifacts, run full suite/CI, dogfood
   from the packed archive; human approves tags/branch creation/publication.
   `v3.0.0-rc.N` uses prerelease automation; final `v3.0.0` only after all v3
   milestones and acceptance criteria pass.

## 6. Definition of Done (every milestone PR)

- [ ] Changes match the milestone scope; non-goals untouched.
- [ ] Behavior changes have tests; existing tests updated only where intended;
      full suite and native coverage gate pass.
- [ ] Built release archive verified (allowlist, no `__pycache__`, root README +
      docs links resolve, intended launcher/commands packaged).
- [ ] CI static/package/smoke tests and architecture tests updated for any
      launcher/command/path changes.
- [ ] User-facing docs updated only for shipped behavior; lifecycle facts remain
      canonical in `docs/compatibility.md` (no duplicated policy drift).
- [ ] No compatibility aliases/shims, new dependencies, or unrelated refactors.
- [ ] Independent rollback possible by reverting the PR.
