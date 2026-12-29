# Vibe Toolkit 2.1.1 Release Notes

Vibe Toolkit 2.1.1 is a maintenance release with no CLI behavior changes. It
adds characterization guardrails and makes release tarball contents clean and
deterministic. Compatibility remains with OpenCode v1.19.6+ and v2; see
[`docs/compatibility.md`](compatibility.md) for the support matrix.

## Highlights

- **Characterization guardrails:** tests pin current entry-point defaults,
  flags, and exit codes, plus isolated temporary project, HOME/XDG, and
  OpenCode database helpers, without touching real user config or databases.
- **Tarball hygiene:** release archives now use explicit file allowlists and
  exclude `__pycache__`, `*.pyc`, and untracked development artifacts even when
  present in the working tree.
- **Deterministic file modes:** only genuine command scripts are executable;
  internal modules, package modules, templates, docs, and data are `0644`.
- **Systematic release notes:** every `docs/release-notes-*.md` is included in
  the archive automatically instead of a hardcoded historical list.

## Upgrade notes

- No CLI changes or project migration are required.
- Re-download the 2.1.1 tarball if you want the cleaned archive; re-extract it
  over the existing install directory as documented in
  `docs/INSTALL_TARBALL.md`.
- Certified OpenCode v2 version for this release: 2.5.1.
