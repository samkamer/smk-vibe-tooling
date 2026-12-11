# Changelog

All notable changes to the Vibe Toolkit. Versions follow SemVer.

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
