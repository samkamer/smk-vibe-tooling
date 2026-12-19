# Vibe Toolkit 2.1.0 Release Notes

Vibe Toolkit 2.1.0 delivers the M4 project-wiki feature line: one committed
`wiki/` tree, four new SDLC slash commands, granular command selection, and
demand-driven wiki checks — while preserving compatibility with OpenCode
v1.19.6+ and v2. See [`docs/compatibility.md`](compatibility.md) for the
support matrix.

## Highlights

- **Project wiki scaffold:** idempotent `wiki/` scaffolding with canonical
  `wiki/index.md`, page groups (`requirements/`, `user-stories/`,
  `project-plan/`, `architecture-design/`), templates, backups, and
  `--skip-customized` preservation of customized files.
- **Four new wiki commands:** `/analyse-requirements`,
  `/build-user-stories`, `/build-project-plan`, and `/build-design`. All are
  read-only until explicit human confirmation in a subsequent turn, write only
  their own page and index row, and never self-approve or silently rewrite
  cross-artifacts. `/analyse-requirements` preserves raw user wording
  separately from clarifications/constraints/open questions.
- **User story rubric:** INVEST criteria, vertical slicing, testable acceptance
  criteria, Definition of Ready/Done, dependencies/spikes, stable `REQ-*`
  links, and T-shirt sizing (`XS`–`XL` or `unestimated`) with confidence
  anchors — no story points.
- **Canonical link formats:** typed `## Links` (`Upstream`, `Downstream`,
  `Supersedes`, `Superseded by`, `Sources`) and a fixed `wiki/index.md` table.
- **Demand-driven wiki checks:** `python3 -m vibe_toolkit.wiki_checks --root .`
  validates index completeness, duplicate/immutable IDs, link reciprocity,
  supersedes references, provenance/staleness, and `Sources` targets.
- **Granular command selection:** `setup-commands.sh` with `--local/--global`,
  `--group workflow|practices`, `--tag handoff|wiki`, `--commands`, `--all`,
  and read-only `--list` with installed status.
- **Handoff/resume wiki pointers:** `/handoff` variants include conditional
  `## Wiki Impact` pointers; `/resume` variants reference only relevant wiki
  pages on demand — never whole-tree loading or automatic rewrites.

## Behavior changes (upgrade notes)

- **Installer defaults are now scoped.** `setup-vibe.sh` installs only
  `workflow` commands by default; add `--install-practices` for practices and
  wiki scaffold (`--no-wiki` omits wiki scaffold/commands).
  `guard-project.py --install-commands` installs workflow + non-wiki practices
  (`--install-wiki` adds wiki scaffold/commands). `setup-handoff.sh` and
  `global-handoff-setup.sh` install only the `handoff`-tagged commands. Use
  `setup-commands.sh` for granular control; existing customized commands and
  unrelated files are backed up or preserved as before.
- **Coverage gate raised:** CI now measures subprocess CLI tests and enforces
  a 92% coverage baseline (up from 40%).
- Re-run `setup-vibe` or `guard-project.py --install-commands` in projects to
  refresh to the latest templates and scoped defaults; customizations are
  backed up or preserved.
- Certified OpenCode v2 version for this release: 2.5.1.
