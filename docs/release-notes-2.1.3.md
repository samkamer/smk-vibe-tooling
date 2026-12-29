# Vibe Toolkit 2.1.3 Release Notes

Vibe Toolkit 2.1.3 is the final 2.1.x maintenance baseline release with no CLI
behavior changes. It fixes the documented wiki-check invocation for arbitrary
project directories and enables CI coverage for the `release/2.1` maintenance
branch. Compatibility remains with OpenCode v1.19.6+ and v2; see
[`docs/compatibility.md`](compatibility.md) for the support matrix.

## Highlights

- **Wiki-check from any project directory:** the documented invocation is now
  `PYTHONPATH=/path/to/toolkit python3 -m vibe_toolkit.wiki_checks --root .`,
  with `/path/to/toolkit` pointing at the directory containing `vibe_toolkit/`
  (repository root or installed `tools/` directory).
- **Maintenance-branch CI:** `.github/workflows/ci.yml` now runs push and pull
  request checks on `release/2.1` in addition to `main` and `release/1.x`.
- **Historical branch documented:** the older `release/2.1.0` branch is recorded
  as archived in favor of `release/2.1` for 2.1.x maintenance.

## Upgrade notes

- No CLI changes or project migration are required.
- Re-download the 2.1.3 tarball for the documented wiki-check fix; re-extract it
  over the existing install directory as documented in
  `docs/INSTALL_TARBALL.md`.
- This is the final 2.1.x maintenance baseline; critical fixes follow the policy
  in `docs/compatibility.md`.
- Certified OpenCode v2 version for this release: 2.5.1.
