# Changelog

All notable changes to the Vibe Toolkit. Versions follow SemVer.

## [Unreleased]

### Removed
- `setup-global-model-choices.sh`: use `setup-model-choices.sh --global` or
  `vibe models install --global`.
- `select-openrouter-models-optimized-for-cost.py`: use
  `recommend-models.py --engine-select --output candidate_models.json` then
  `setup-model-choices.sh`.
- `--config` target support on the model-choice installers: use
  `--local`/`--global` with `--project-root`.

## [2.2.0] - 2026-12-29

### Added
- Additive `vibe` bridge CLI (`vibe setup`, `vibe guard`,
  `vibe models show|install|recommend|search`, `vibe commands`,
  `vibe audit compare|compute`, `vibe wiki-check`, `vibe version`) with
  launcher packaging, CI verification, and bridge documentation. Existing
  commands remain unchanged until v3.0.0.
- `vibe commands --tag handoff --local --exclude` preserves the local
  `.git/info/exclude` behavior while using the structured catalog installer
  output.

### Changed
- Extracted shell-wrapper logic into package modules (`vibe_toolkit.handoff`,
  `vibe_toolkit.model_choices`, `vibe_toolkit.search`) with wrapper parity.
- Brought 2.1.x review fixes forward to the 2.2.0 line: archive README links
  point to GitHub repository docs, `CHANGELOG.md` is bundled in the archive,
  and release builds reject invalid versions, symlinked inputs, and invalid
  release-note filenames.

## [2.1.3] - 2026-12-29

### Fixed
- Documented wiki-check invocation now works from arbitrary project
  directories with `PYTHONPATH=/path/to/toolkit python3 -m vibe_toolkit.wiki_checks --root .`;
  added subprocess coverage from a temporary project directory.

### Changed
- CI push/PR checks now include the `release/2.1` maintenance branch; the
  historical `release/2.1.0` branch is documented as archived in favor of
  `release/2.1`.
- Final 2.1.x maintenance baseline release; no CLI behavior changes.

## [2.1.2] - 2026-12-29

### Fixed
- Archive `README.md` now resolves every relative link: relocated docs point
  under `docs/`, and repository-only links (`SPEC.md`, `contributors.md`,
  `CHANGELOG.md`, Snap install notes) are rendered as plain text instead of
  broken links.

### Changed
- Archive link tests now scan the extracted root `README.md` and `docs/*.md`
  and verify `docs/plans/` is not packaged.
- Verified lifecycle status vocabulary and status table alignment in
  `docs/compatibility.md` and `docs/v2-architecture-review.md`.

## [2.1.1] - 2026-12-29

### Added
- Characterization guardrail tests pin current entry-point defaults, flags,
  exit codes, and archive/README link behavior with isolated temporary
  projects, HOME/XDG paths, and OpenCode databases (no CLI behavior changes).

### Fixed
- Release tarballs now use explicit file allowlists, exclude `__pycache__`,
  `*.pyc`, and dev artifacts, include all `docs/release-notes-*.md`
  systematically, and mark only genuine command scripts executable.

## [2.1.0] - 2026-12-19

### Added
- M4.1 foundation: restricted stdlib wiki metadata/index/link parser and
  canonical formats (`vibe_toolkit/wiki.py`), idempotent `wiki/` scaffold with
  backups/`--skip-customized`, and `setup-commands.sh` granular command
  selector/listing tool.
- M4.1 wiki command templates: `/analyse-requirements` (raw input preserved
  separately, canonical `Sources` source links, impact summary, no
  self-approval) and `/build-user-stories` (INVEST rubric, T-shirt sizing,
  testable acceptance criteria, REQ links, rubric self-check).
- M4.2 wiki plan/design templates: `/build-project-plan` (milestones and
  session-sized iterations, dependency/cross-coupling analysis, exit criteria,
  risks/buffers) and `/build-design` (DESIGN/ADR options, consequences,
  invariants, security/UX/testing, rejected options).
- M4.3 deterministic wiki checks: new L1 `vibe_toolkit/wiki_checks.py` module/CLI
  for demand-driven index/ID/link/supersedes/provenance and staleness checks
  with `Sources` link validation.
- M4.3 handoff/resume integration: `/handoff` and `/resume` variants include
  conditional wiki-impact pointers and on-demand wiki references without
  auto-loading or auto-editing wiki pages.

### Changed
- CI coverage now measures subprocess CLI tests via `COVERAGE_PROCESS_START`
  and enforces the 92% baseline (`.coveragerc` + coverage sitecustomize hook).
- Command catalog metadata adds `workflow`/`practices` groups and `handoff`/
  `wiki` tags. Installer defaults are now scoped: `setup-vibe.sh` installs
  `workflow` only by default (`--install-practices`/`--no-wiki` opt-in);
  `guard-project.py --install-commands` installs workflow + non-wiki practices
  (`--install-wiki` adds wiki scaffold/commands); `setup-handoff.sh` and
  `global-handoff-setup.sh` install only `handoff`-tagged commands.

## [2.0.2] - 2026-12-19

### Added
- Quickstart (`docs/quickstart.md`) and full User Guide (`docs/user-guide.md`)
  split from the former getting-started guide; README is a landing page.
- Canonical documentation ownership for compatibility, access policy, and
  command catalog/extensibility.

### Changed
- Architecture contract allows acyclic L1-to-L1 reuse while keeping L0/L1/L2
  boundaries; architecture tests cover package cycles, root-script imports,
  and legacy shim delegation.
- Model catalog constants and shared config helpers moved under package owners
  (`vibe_toolkit.catalogs`, `config_io`, `models`, `sessions`); legacy root
  modules remain compatibility shims.
- Session SQLite helpers moved into `vibe_toolkit/sessions.py`.

### Fixed
- Corrected user-guide contradictions for OpenCode version support and v2
  external-directory behavior, command catalog installation guidance, global
  command removal steps, and existing-project setup guidance.
- Release tarball docs now include `docs/agent-policy.md`, use archive-safe
  documentation references/links, and ship quickstart apply commands; setup
  output handles missing quickstart paths safely.

## [2.0.1] - 2026-12-18

### Added
- Native CI coverage baseline for `vibe_toolkit` (40% fail-under), Gitleaks
  secret scanning, and dependency review checks (#67).
- `.github/CODEOWNERS` and maintainers' branch/tag-protection checklist for
  sensitive paths (#68).
- v2.0.1 release notes.

### Changed
- Release examples and tarball docs reference v2.0.1.

### Fixed
- `guard-project.py` on OpenCode v2 now migrates legacy `permission` and `agent`
  blocks into `permissions` and `agents`, preserving custom rules and agent
  model settings instead of leaving mixed-schema config.
- `guard-project.py --help` and the getting-started guide now describe the full
  v2 command catalog and v2 external-directory guardrails accurately.

### Deprecated
- Scheduled removal in v3.0.0 of `setup-global-model-choices.sh`,
  `select-openrouter-models-optimized-for-cost.py`, and hidden
  `recommend-models.py --save`/`--auto-select` aliases (#69). Existing 2.x
  compatibility wrappers remain; migrate to `setup-model-choices.sh`, the pinned
  `recommend-models.py --engine-select --output` flow, and `--output`.

## [2.0.0] - 2026-12-18

### Added
- OpenCode v2-native support with v1.19.6+ parity, Dockerfile and compatibility
  CI matrix, and architecture tests.
- Command-first v2 practice layer: `/review-design`, `/review-code`, and
  `/ux-review` templates through the single command catalog.
- Simple user-authorable command format documented in `docs/commands.md`.
- v2.0.0 release notes in `docs/release-notes-2.0.0.md`.

### Changed
- `guard-project --install-commands` and `setup-vibe` install the expanded
  catalog additively and idempotently while preserving unrelated user commands.
- Review prompts challenge assumptions, failure modes, spec deviations, and test
  gaps and distinguish self-review from independent review.
- UX review requires evidence and human approval via PR/design record/checklist
  (no automated score); coverage minimums are native CI/test-tool configuration.
- Synchronized `policy_version` and access constraints across
  `docs/agent-policy.md`, root templates, installed `.opencode/commands` copies,
  and `POLICY_VERSION` in `guard-project.py`.

### Fixed
- Template drift where installed command copies lagged root templates; drift is
  now test-enforced.

## [1.3.0] - 2026-12-13

### Added
- `toolkit_version.py`, a single `VERSION` source, and `--version` on the setup
  and guard entry points.
- `docs/compatibility.md` describing the toolkit 1.x/2.x and OpenCode v1/v2 matrix.

### Changed
- This line targets OpenCode v1. On OpenCode v2 it now refuses real writes,
  allows read-only and `--dry-run` previews, and directs users to upgrade to
  vibe-toolkit 2.x.
- The release audit now checks `VERSION` against `snapcraft.yaml`.

### Fixed
- Avoid probing schema support with `opencode debug config --pure` on v2.

## [1.2.0] - 2026-12-12

### Added
- `/adopt-best-practices` command: model-driven, project-specific SWE best-practices
  and human-in-the-loop recommendations, grounded in the doctrine. Advisory only —
  writes a report to `.scratch/`, drafts GitHub issues, and files them via `gh` only
  after explicit batch approval (existing labels only; deduped by an
  `[adopt-best-practices]` title prefix).
- Project-agnostic engineering-practices & HITL doctrine in
  `docs/engineering-practices.md`. The always-injected `docs/agent-policy.md` now holds
  only the core invariant + a pointer, keeping per-session context lean. `guard-project`
  writes both docs.

### Changed
- `policy_version` → 2; `handoff`/`handoff-auto` templates and `SPEC.md` updated.
- `guard-project` now backs up a differing `docs/agent-policy.md` /
  `docs/engineering-practices.md` before overwriting (no silent loss of customization).

### Fixed
- `/adopt-best-practices`: clarified network use (only `gh` for approved issues);
  dedupe via title prefix; label existence via `gh label list`; `.scratch/` create/fallback.

## [1.1.2] - 2026-12-12

### Fixed
- Release tarball now packages all command templates that the installers read
  from `tools/`. `guard-project.md` was previously only under `docs/`, so
  `setup-vibe.sh --local-commands` / `--global-commands` and
  `guard-project.py --install-commands` warned and skipped installing the
  `/guard-project` slash command. Added a regression test that builds the
  tarball and asserts every template is present in `tools/`.

## [1.1.1] - 2026-12-12

### Added
- Opinionated zero-arg defaults: `compare_opencode_runs.py` lists recent sessions;
  `active_compute_time.py` measures the most recent root session (`--last N`).

### Changed
- `recommend-models.py`: default `--optimize-for` is now `balanced` (was `cheapest`),
  matching the documented cost/capability default.
- `guard-project.py`: outside a git work tree (and without `--project-root`) it runs
  as `--dry-run` with guidance instead of mutating an arbitrary directory.
- Docs: added a "Default Behavior (zero arguments)" doctrine section.

### Deprecated
- `select-openrouter-models-optimized-for-cost.py`: prints a deprecation warning and
  points to `recommend-models.py --engine-select --output` + `setup-model-choices.sh`.

### Fixed
- Guard: string-form `permission.bash`/`read` values (e.g. `"bash": "allow"`) are now
  normalized and hardened instead of failing semantic verification.

## [1.1.0] - 2026-12-12

### Added
- `setup-model-choices.sh`: project-local model installer that defaults to
  `--local` (pass `--global` for `~/.config/opencode`). Forwards
  `--models-file`/`--dry-run`/`--overwrite`/`--strict`/`--project-root` and
  rejects `--config`.
- `show-model-setup.py`: read-only viewer for global, local, and merged
  effective model config, plus optional TUI state (`--state`, additive) and
  `--json`. Honors `XDG_CONFIG_HOME`/`XDG_STATE_HOME`/`SNAP_REAL_HOME`.
- `--local`/`--global`/`--project-root` options on `setup-global-model-choices.sh`.
- Snap: `setup-model-choices` and `show-model-setup` apps; `opencode-state`
  (read-only) plug for TUI state.
- Shared `opencode_config.extract_configured_models()`.
- `recommend-models`: metadata-driven open-source detection
  (`is_open_weight` / `hugging_face_id`, with legacy allowlist fallback).
- Guard hardening: merge project `instructions` for `docs/agent-policy.md`;
  broaden `sudo` denials; deny `explore` sub-agent bash/shell; V2
  `external_directory` deny with toolkit-dir + `opencode.db*` allows;
  strength-aware merge that never weakens existing rules; semantic post-write
  verification via `opencode debug config --pure`.

### Changed
- `setup-vibe.sh` now drives `setup-model-choices.sh`.
- Local model-config backups are written under `.scratch/cache/` instead of the
  project root.
- Config validation runs from an isolated cwd to avoid cwd config leakage.

### Deprecated
- `setup-global-model-choices.sh` (use `setup-model-choices.sh`). Removal
  deferred to a future release; a runtime warning is printed unless invoked by
  the wrapper.

### Fixed
- `show-model-setup --effective` loads both configs for selective invocations.
- JSON `found` reflects file presence for empty-but-valid configs.
- Malformed configs are reported instead of silently treated as missing.
- Cleaner CLI errors (missing option values, nonexistent `--project-root`).

### Repo
- Stop tracking built `.snap` artifacts (`*.snap` gitignored).

## [1.0.5] - prior release

See GitHub Releases for earlier history.
