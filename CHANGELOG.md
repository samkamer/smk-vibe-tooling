# Changelog

All notable changes to the Vibe Toolkit. Versions follow SemVer.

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
