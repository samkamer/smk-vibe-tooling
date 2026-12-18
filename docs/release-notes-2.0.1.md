# Vibe Toolkit 2.0.1 Release Notes

Vibe Toolkit 2.0.1 is a maintenance release for the OpenCode v2 M2 line,
preserving compatibility with OpenCode v1.19.6+ and v2. See
[`docs/compatibility.md`](compatibility.md) for the support matrix.

## Highlights

- **OpenCode v2 guard migration fix:** `guard-project.py` now migrates legacy
  `permission` and `agent` blocks into v2 `permissions` and `agents` while
  preserving custom rules, nested fields, and agent model settings.
- **CLI/docs accuracy:** `--help` and the getting-started guide now describe the
  full v2 command catalog and v2 external-directory guardrails accurately.
- **CI hardening:** pytest runs with a native `vibe_toolkit` coverage baseline,
  and CI includes Gitleaks secret scanning plus dependency review on pull
  requests.
- **Repository governance:** added `.github/CODEOWNERS` and a manual
  branch/tag-protection checklist for sensitive paths in `contributors.md`.
- **Deprecation schedule:** legacy `setup-global-model-choices.sh`,
  `select-openrouter-models-optimized-for-cost.py`, and hidden
  `recommend-models.py --save`/`--auto-select` aliases are scheduled for removal
  in v3.0.0; 2.x compatibility wrappers remain.

## Upgrade notes

- Re-download the 2.0.1 tarball and extract over the existing install directory.
- Re-run `setup-vibe` or `guard-project.py --install-commands` in projects to
  refresh to the latest templates and migrated v2 config.
- Customized command files and policy/config files are backed up by default.
- Certified OpenCode v2 version for this release: 2.5.1.
