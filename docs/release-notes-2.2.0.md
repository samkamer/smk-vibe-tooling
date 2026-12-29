# Vibe Toolkit 2.2.0 Release Notes

Vibe Toolkit 2.2.0 is the short-lived additive bridge release. It introduces
the `vibe` CLI launcher while keeping all existing commands unchanged until
v3.0.0. Compatibility remains with OpenCode v1.19.6+ and v2; see
[`docs/compatibility.md`](compatibility.md) for the support matrix.

## Highlights

- **Additive `vibe` bridge:** `vibe` maps the existing toolkit workflows:
  - `vibe setup` (`setup-vibe.sh`)
  - `vibe guard` (`guard-project.py`)
  - `vibe models show` (`show-model-setup.py`)
  - `vibe models install` (`setup-model-choices.sh`; local default, `--global`;
    `--config` intentionally unsupported)
  - `vibe models recommend` (`recommend-models.py`)
  - `vibe models search` (`zdrcompliant-model-search.sh`)
  - `vibe commands` (`setup-commands.sh`, including
    `--tag handoff --local --exclude`)
  - `vibe audit compare` / `vibe audit compute`
  - `vibe wiki-check` (`vibe_toolkit.wiki_checks`)
  - `vibe version` / `vibe --version` (`toolkit_version.py`)
- **Precedence guidance:** use `vibe`; old commands remain unchanged until
  v3.0.0. Nothing is renamed or removed in this bridge release.
- **Package extraction:** handoff wrappers, model-choice wrapper parsing/git
  root handling, and ZDR search now live in `vibe_toolkit` modules with parity
  tests.
- **Archive/release fixes:** archive README links point at repository docs,
  `CHANGELOG.md` is bundled under `docs/`, and release builds reject invalid
  versions, symlinked inputs, and misnamed release-note files.

## Upgrade notes

- No CLI migration is required; old commands keep working through 2.2.0.
- Prefer `vibe` for new workflows; see `vibe --help` and `docs/user-guide.md`.
- Re-download the 2.2.0 tarball for the archive and release-build fixes.
- `2.2.0` has no maintenance branch and is EOL at `v3.0.0`.
- Certified OpenCode v2 version for this release: 2.5.1.
