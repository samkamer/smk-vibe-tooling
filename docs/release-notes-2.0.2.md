# Vibe Toolkit 2.0.2 Release Notes

Vibe Toolkit 2.0.2 is a maintenance release completing the M2.8 remediation
for the v2 line, preserving compatibility with OpenCode v1.19.6+ and v2. See
[`docs/compatibility.md`](compatibility.md) for the support matrix.

## Highlights

- **Documentation restructure:** README is now a landing page, with a new
  [`docs/quickstart.md`](quickstart.md) five-minute path and full
  [`docs/user-guide.md`](user-guide.md). Links, packaging, and discoverability
  were updated; the legacy getting-started guide redirects to the new guide.
- **Documentation accuracy:** corrected minimum OpenCode version guidance,
  v2 external-directory defaults, command catalog/uninstall/setup guidance,
  and archive-safe documentation links; bundled `docs/agent-policy.md` in the
  tarball.
- **Layer contract:** L0/L1/L2 architecture permits acyclic L1-to-L1 reuse;
  architecture tests cover cycles, root-script imports, legacy shims, and
  tarball links.
- **Consolidated ownership:** read-only session helpers moved to
  `vibe_toolkit/sessions.py`; model catalog/config ownership consolidated
  under package owners with compatibility shims kept.

## Upgrade notes

- Re-download the 2.0.2 tarball and extract over the existing install directory.
- Re-run `setup-vibe` or `guard-project.py --install-commands` in projects to
  refresh templates and migrated v2 configuration.
- Customized command files and policy/config files are backed up by default.
- Certified OpenCode v2 version for this release: 2.5.1.
