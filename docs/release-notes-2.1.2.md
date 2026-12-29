# Vibe Toolkit 2.1.2 Release Notes

Vibe Toolkit 2.1.2 is a maintenance release with no CLI behavior changes. It
fixes archive README links and verifies the seeded lifecycle documentation.
Compatibility remains with OpenCode v1.19.6+ and v2; see
[`docs/compatibility.md`](compatibility.md) for the support matrix.

## Highlights

- **Archive-safe README:** the tarball README is rendered from the repository
  README with relocated documentation links rewritten to `docs/` and
  repository-only links converted to plain text.
- **No internal docs bundled:** `docs/plans/` and other repository-only docs are
  not included in the archive.
- **Archive link coverage:** tests scan the extracted root `README.md` as well
  as `docs/*.md`, including anchor links, so every archive-relative link must
  resolve.
- **Lifecycle verification:** status vocabulary and the lifecycle table remain
  aligned with the canonical policy in `docs/compatibility.md`.

## Upgrade notes

- No CLI changes or project migration are required.
- Re-download the 2.1.2 tarball for archive-safe README links; re-extract it
  over the existing install directory as documented in
  `docs/INSTALL_TARBALL.md`.
- Certified OpenCode v2 version for this release: 2.5.1.
