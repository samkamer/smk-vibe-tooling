# Vibe Toolkit 2.0.0 Release Notes

Vibe Toolkit 2.x targets OpenCode v2 natively while preserving full parity for
existing setup, guard, and model tools on OpenCode v1.19.6+. See
[`docs/compatibility.md`](compatibility.md) for the support matrix.

## Highlights

- **OpenCode v2 support:** v2 `permissions`/`agents` config emission, isolated
  HOME/`--standalone` validation, and clear warnings/skips for v2-only
  capabilities on v1.
- **Verified compatibility CI:** Dockerfile + CI matrix against pinned OpenCode
  v1.19.6 and the latest v2 release, with architecture and smoke tests.
- **Command-first practice layer:** new `/review-design`, `/review-code`, and
  `/ux-review` templates shipped through the single command catalog, added
  automatically by guard/setup `--install-commands` (additive, idempotent,
  collision-safe).
- **User-authorable commands:** documented simple Markdown/frontmatter format for
  `.opencode/commands` and global commands in [`docs/commands.md`](commands.md).
- **Policy/template drift fix:** `policy_version` and access constraints are
  synchronized across `docs/agent-policy.md`, root command templates, generated
  `.opencode/commands/` copies, and `POLICY_VERSION` in `guard-project.py`,
  enforced by tests.
- **Review discipline:** design/code reviews challenge assumptions, failure
  modes, spec deviations, and test gaps, and distinguish self-review from
  independent review.
- **UX review is evidence-based:** accessibility, keyboard/screen-reader use,
  loading/empty/error states, copy/i18n, permissions/consent, and docs require
  cited evidence and human approval via PR review, design record, or checklist —
  no automated score.
- **Coverage configuration:** coverage minimums are documented as native
  CI/test-tool configuration, without introducing an L0/L1 gate framework,
  policy schema, parser, or registry.

## Upgrade notes

- Users on the OpenCode v1 line should stay on `release/1.x`; it is unaffected
  by v2 changes.
- From toolkit 1.x on `main`, upgrade to 2.0.0 and re-run `setup-vibe` or
  `guard-project.py --install-commands` to refresh templates. Customized command
  files are backed up by default.
- Certified OpenCode v2 version for this release: 2.5.1.
