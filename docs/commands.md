# Slash Commands and User-Authorable Command Format

The toolkit v2 practice layer is command-first: workflows live in simple
Markdown command files under OpenCode's command directories rather than in a
custom policy schema, parser, or gate framework.

## Where commands live

- **Project-local:** `.opencode/commands/<name>.md` (preferred for project-specific
  rules and overrides; project commands take precedence over global ones).
- **Global:** `~/.config/opencode/commands/<name>.md` (honors `XDG_CONFIG_HOME`).

The command name is the filename without `.md`, so `review-code.md` becomes
`/review-code`.

## Simple user-authorable format

A command is plain Markdown with an optional frontmatter `description`:

```md
---
description: Check this repository's release checklist before tagging
---
Read `.github/workflows/ci.yml` and `CHANGELOG.md`, then list unmet release
requirements with `path:line` evidence. Do not tag or publish.
```

That is the whole format: no schema registry, custom parser, or runtime code is
needed. Keep prompts specific, evidence-based, and read-only by default; state
any mutating action and require explicit human approval for it.

## Toolkit catalog and updates

The single command catalog is `vibe_toolkit/catalogs.py` (`COMMAND_CATALOG`).
Installing through any entry point reads root templates from the toolkit
directory:

```bash
setup-handoff.sh                         # project-local commands
global-handoff-setup.sh                  # global commands
python3 guard-project.py --install-commands
setup-vibe.sh                            # guard commands by default
```

Installation is additive and idempotent:

- Existing unrelated user-authored commands are preserved.
- Catalog files that differ are reported as collisions; the default backs up
  before updating, or use `--skip-customized` / `--on-conflict ask`.
- Re-running with no changes produces no backups or spurious diffs.
- A missing catalog template fails cleanly without a partial install.

Catalog templates shipped in v2.0.x:

| Command | Purpose |
| --- | --- |
| `/handoff`, `/resume` | Session handoff and resume with explicit access constraints |
| `/handoff-auto`, `/resume-auto` | Routing-aware variants for `openrouter/auto` |
| `/guard-project` | Initialize or refresh project guardrails and permissions |
| `/adopt-best-practices` | Recommend project-specific SWE/HITL practices (advisory) |
| `/review-design` | Design review: assumptions, failure modes, spec deviations, test gaps |
| `/review-code` | Code review: the same lens with diff evidence and self vs independent review |
| `/ux-review` | Evidence-required UX review with human approval (no auto-score) |

`/review-design` and `/review-code` must state whether the review is a
**self-review** or an **independent review**; neither replaces human merge
approval. `/ux-review` covers accessibility, keyboard/screen-reader use,
loading/empty/error states, copy/i18n, permissions/consent, and docs; evidence is
required and a human records approval via PR review, design record, or checklist
(never an automated score).

## Adding or extending commands

- **User-authored project/global commands:** add a Markdown file under
  `.opencode/commands/` (project) or `~/.config/opencode/commands/` (global)
  using the format above. Project-local commands take precedence over global
  ones. Keep prompts read-only by default and require explicit human approval
  for mutating actions.
- **Toolkit-shipped catalog commands:** add the root template `<name>.md` with
  frontmatter `description`, add a `CommandSpec` entry to `COMMAND_CATALOG` in
  `vibe_toolkit/catalogs.py`, update the catalog table in this document and
  related user-doc references, and add tests covering catalog discovery,
  packaging (tarball and snap), and collision/backup behavior. The installers
  are additive and preserve customized/unrelated files; never bypass the
  catalog installer with a separate command list.

## Policy and template drift

Templates that summarize defaults carry `policy_version: 2`, synchronized with
`docs/agent-policy.md` and `POLICY_VERSION` in `guard-project.py`. Installed
copies under `.opencode/commands/` are generated from the root templates; the
test suite checks that doc, constant, root templates, and installed copies stay
in sync. Coverage minimums belong in the project's native CI/test-tool
configuration, not in a toolkit policy schema.
