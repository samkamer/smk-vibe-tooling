# M4 Project-Wiki Design and Contracts (v2.4.0 / M4.0)

Status: approved (design milestone only; no implementation).
Source of truth for scope: [`docs/v2-architecture-review.md`](v2-architecture-review.md) §10.

This document finalizes the M4.0 design contracts for the single committed
`wiki/` tree and the four wiki slash commands. It intentionally defines no
runtime gate framework and does not create the `wiki/` tree in this milestone.

## 1. Scope and non-goals

In scope:
- One committed `wiki/` tree with `wiki/index.md` and four page groups.
- Stable IDs, bidirectional links, lifecycle statuses, and approval/provenance
  metadata.
- Create-or-update contracts for `/analyse-requirements`,
  `/build-user-stories`, `/build-project-plan`, and `/build-design`.
- Impact summaries with no silent cross-artifact rewrites.
- Later setup scaffold, catalog registration, maintenance, and handoff/resume
  integration contracts (implemented in M4.1-M4.3).

Non-goals:
- No deterministic wiki gate framework or M3 policy/evidence schema in M4.0.
- No automatic full-wiki loading into agent context.
- No automatic cross-artifact rewriting or self-approval.
- No implementation of setup scaffolding, command templates, or validators in
  this milestone.

## 2. Single-wiki structure

The repository has one committed wiki tree, not per-domain wikis:

```text
wiki/
  index.md
  requirements/
    REQ-001.md
  user-stories/
    US-001.md
  project-plan/
    MS-001.md
    ITER-001.md
  architecture-design/
    DESIGN-001.md
    ADR-001.md
```

Rules:
- `wiki/index.md` is the single entry point and index of artifact IDs, titles,
  groups, statuses, and relative links. It does not replace reading a target
  page.
- Page groups are fixed: `requirements/` (`REQ-`), `user-stories/` (`US-`),
  `project-plan/` (`MS-`/`ITER-`), and `architecture-design/`
  (`DESIGN-`/`ADR-`).
- Each artifact page is one Markdown file named by its stable ID, for example
  `wiki/requirements/REQ-001.md`. IDs are unique across the whole wiki.
- Pages are committed source artifacts and stay human-readable/editable with
  plain Markdown. No hidden database or generated-only format is required.
- `wiki/` is loaded on demand only. Commands read `wiki/index.md` and the
  relevant linked pages, never the whole tree by default.

### Index format

`wiki/index.md` uses one fixed Markdown table:

```md
| ID | Title | Group | Status | Link |
| --- | --- | --- | --- | --- |
| REQ-001 | Short title | requirements | draft | [REQ-001](requirements/REQ-001.md) |
```

- Columns are fixed in this order; `Group` is the page group directory and
  `Status` is the page lifecycle status.
- Rows are ordered by group (`requirements`, `user-stories`, `project-plan`,
  `architecture-design`) then ID sequence.
- Links are relative POSIX paths from `wiki/index.md`; titles must not contain
  unescaped `|` (escape as `\|` if needed).
- Commands update only the row for the page they create/update and preserve all
  unrelated rows.

### Link format

The `## Links` section uses fixed typed relative-link bullets:

```md
## Links

- Upstream: [REQ-001](../requirements/REQ-001.md)
- Downstream: [US-001](../user-stories/US-001.md)
```

- Recognized types are `Upstream`, `Downstream`, `Supersedes`,
  `Superseded by`, and `Sources`; repeat a bullet for multiple links of one
  type.
- Wiki artifact links use relative POSIX paths from the current page to the
  target `.md` file; target ID is derived from the target filename. `Sources`
  links point to source-of-truth/input `.md` files using relative POSIX paths
  from the page's workspace location (for example `- Sources: [SPEC](../../SPEC.md)`)
  and are validated as existing workspace files rather than reciprocal wiki
  links.
- Deterministic checks parse Markdown links only within `## Links`, normalize
  paths relative to the page, validate `Sources` targets, and verify reciprocity
  for `Upstream`/`Downstream`; `Supersedes`/`Superseded by` consistency is
  reported separately.
- A newly created draft page may temporarily have asymmetric links until the
  human applies the proposed reciprocal backlink edit; checks report this as a
  warning/finding, not a silent rewrite. No richer link syntax is required for
  v2.4.

## 3. Stable IDs and page metadata

### ID format

| Prefix | Artifact | Filename example |
| --- | --- | --- |
| `REQ-` | Requirement | `REQ-001.md` |
| `US-` | User story | `US-001.md` |
| `MS-` | Milestone | `MS-001.md` |
| `ITER-` | Session-sized iteration | `ITER-001.md` |
| `DESIGN-` | Architecture/design decision record | `DESIGN-001.md` |
| `ADR-` | ADR-style decision record | `ADR-001.md` |

IDs use a three-digit zero-padded sequence (expand digits if needed, never
reuse). Once assigned, an ID is immutable and never reused even if an artifact
is superseded. Immutability applies once an ID is merged into shared history: if
two unmerged drafts allocate the same ID, a human may reallocate one draft
before merge after recording the resolution in the impact summary/PR; duplicate
IDs discovered at merge or validation are reported for resolution. No
reservation or locking system is required. Commands allocate the next unused ID
per prefix under the target group and report the allocation in the impact
summary.

### Required front matter

Every wiki page starts with YAML front matter:

```yaml
---
id: US-001
type: user-story
title: Short descriptive title
status: draft            # draft | approved | stale | superseded
created: 2026-12-18
updated: 2026-12-18
provenance:
  command: /build-user-stories
  base: <git commit SHA or null>
  dirty: false            # true when working tree had uncommitted changes
approval:
  required: true
  approved_by: null      # human name/handle only
  approved_at: null
  evidence: null         # PR review, design record, or checklist link
supersedes: null
---
```

Metadata rules:
- Front matter uses a restricted canonical YAML subset owned by one L0 stdlib
  parser/serializer in `vibe_toolkit/` (classified in `LAYER_OF`): fixed keys,
  scalar values, and one-level nested maps only; no anchors, aliases, flow
  collections, block scalars, custom tags, or arbitrary YAML. Commands emit only
  this subset; checks parse it deterministically and report malformed metadata.
  Existing command frontmatter parsing remains separate unless a shared
  implementation is justified.
- `provenance.base` is a full git commit SHA or `null` when unavailable;
  `dirty` records whether the working tree had uncommitted inputs at generation.
  Staleness checks use `base`/`dirty` deterministically; when `base` is `null` or
  not in git, staleness is reported as unknown rather than guessed.
- `status` lifecycle: `draft` -> `approved` -> `stale` or `superseded`.
  `stale` means the artifact may no longer match upstream input; `superseded`
  points to the replacement ID via `supersedes`/links.
- Commands may create/update `draft` content only. They must never set
  `status: approved`, populate `approved_by`/`approved_at`, invent `evidence`,
  or self-approve. Only a human review/PR/design record can transition to
  `approved` or record approval metadata.
- `provenance` records the generating command and base reference so staleness
  can be evaluated later. It is descriptive metadata, not an enforcement gate.
- Existing approved content is preserved on update; changes to approved prose,
  IDs, status, or approval fields require a proposed diff and explicit human
  confirmation.

### Bidirectional links

Each page includes a `## Links` section with typed relative links, for example:

```md
## Links

- Upstream: [REQ-001](../requirements/REQ-001.md)
- Downstream: [US-001](../user-stories/US-001.md)
```

Contract:
- Links must be reciprocal: if US-001 links to REQ-001, REQ-001 lists/link to
  US-001 or the asymmetry is reported as a finding/stale warning.
- Commands create the new page's outgoing links and propose the reciprocal
  upstream edit in the impact summary. They must not silently rewrite an
  upstream artifact to add a backlink; applying the proposal requires explicit
  human confirmation.
- Removing a link or superseding a page is also an impact-summary operation,
  not a silent rewrite.
- `wiki/index.md` rows may be updated by a command only for the page it just
  created/updated; all unrelated rows must be preserved.

## 4. Source-of-truth boundaries

The wiki does not duplicate normative ownership:

| Artifact | Source of truth | Wiki relationship |
| --- | --- | --- |
| Technical specification | `SPEC.md` | Wiki references requirements/design; does not replace spec contracts |
| Access/environment policy | `docs/agent-policy.md` | Commands inherit constraints; wiki must not weaken policy |
| Engineering practices | `docs/engineering-practices.md` | Wiki records project practices/evidence by reference |
| Architecture/release plan | `docs/v2-architecture-review.md` | Wiki design/plan pages link to it; M4 contracts stay aligned |
| Command format/catalog | `docs/commands.md`, `vibe_toolkit/catalogs.py` | Wiki commands use the existing simple command format/catalog |

If a wiki page conflicts with a source-of-truth document, the source-of-truth
document wins; the command reports the conflict and proposes a wiki update or
marks it stale in the impact summary. Never rewrite a source-of-truth document
from a wiki command without explicit human approval.

## 5. Command contracts

All four commands:
- Are installed through the single command catalog as root templates plus
  catalog metadata; no custom parser/registry is needed.
- Are read-only by default until the user confirms writes; they show an impact
  summary before writing.
- Are create-or-update (upsert): find an existing artifact by stable ID or
  explicit target path, or allocate a new ID. Never silently overwrite existing
  custom/approved content.
- Self-check their required rubric/fields and report failures and open questions
  before writing. A failed rubric check blocks the write unless the human
  explicitly requests a draft with listed failures (open questions may remain
  in a draft, but must be clearly recorded).
- Never mark human approval, never silently rewrite upstream artifacts, and
  never load the whole wiki into context.

### Catalog grouping and install selection

All catalog commands keep one `COMMAND_CATALOG` with `CommandSpec` metadata for:

- `group`:
  - `workflow`: `/handoff`, `/resume`, `/handoff-auto`, `/resume-auto`,
    `/guard-project`.
  - `practices`: `/review-design`, `/review-code`, `/ux-review`,
    `/adopt-best-practices`, `/analyse-requirements`, `/build-user-stories`,
    `/build-project-plan`, `/build-design`.
- `tags`/markers:
  - `handoff` on the four handoff/resume flavors.
  - `wiki` on the four wiki commands.

All installers select catalog specs through one shared filter helper; no
duplicate command lists.

Default install matrix:

- `setup-vibe.sh`: installs `workflow` only by default.
  `--install-practices` additionally installs all `practices` commands
  (including the four wiki commands and, in project-scoped flows, the wiki
  scaffold); `--no-wiki` is a modifier for `--install-practices` that excludes
  the wiki scaffold and four wiki commands. `--no-wiki` without
  `--install-practices` fails cleanly.
- `guard-project.py --install-commands` / existing-project refresh: installs
  `workflow` and non-wiki `practices` commands by default; `--install-wiki`
  additionally installs the wiki scaffold and four wiki commands.
- `setup-handoff.sh` and `global-handoff-setup.sh`: install only the `handoff`
  tagged commands (`/handoff`, `/resume`, `/handoff-auto`, `/resume-auto`).
- `--install-wiki` and `--no-wiki` are mutually exclusive; unknown or
  conflicting flags fail before any write.

### `setup-commands.sh` power-user installer

Add a thin documented `setup-commands.sh` wrapper over the shared installer
(`vibe_toolkit/commands.py`, currently exposed only as an internal module CLI)
for granular per-command control. It must reuse the single catalog/filter/
installer and add no separate command list or registry.

Interface:

- Scope: `--local` (default), `--global`, `--project-root PATH`.
- Selection: `--group workflow|practices`, `--tag handoff|wiki`,
  `--commands name[,name...]`, `--all`; `--list` shows commands, groups, tags,
  and installed status (read-only).
- Existing safety flags: `--dry-run`, `--skip-customized`,
  `--on-conflict backup|skip|ask`, `--version`, `--help`.
- If no selector is given, default to `workflow` (consistent with
  `setup-vibe.sh`); unknown command/group/tag names and conflicting selectors
  fail before any write; validate selected templates before partial writes.
- `--install-wiki` is accepted as a convenience alias for `--tag wiki` in
  project-scoped flows (creating scaffold only in project-scoped flows);
  conflict rules with `--no-wiki` stay explicit.

### `/analyse-requirements`

- Inputs: raw user request/wording, clarifications/constraints, target `REQ-*`
  ID (for update) or new ID allocation, relevant source links.
- Writes: `wiki/requirements/REQ-*.md` and only its own row in `wiki/index.md`.
- Must preserve the original user wording in a distinct `## Raw input` section,
  separate from `## Clarifications`, `## Constraints`, and `## Open questions`.
- Required fields: problem/goal, actors, scope/non-goals, constraints,
  acceptance intent, open questions, provenance, and `Sources` links to
  source-of-truth/input documents in the canonical `## Links` section.
- Must not invent answers to missing requirements or mark status approved; open
  questions remain explicit for human resolution.

### `/build-user-stories`

- Inputs: upstream `REQ-*` IDs or requirement page(s); existing `US-*` ID for
  update or new allocation.
- Writes: `wiki/user-stories/US-*.md` and only its own row/links in `wiki/index.md`;
  proposes reciprocal `REQ-*` backlinks in an impact summary.
- Rubric self-check before writing: required fields; INVEST criteria; vertical
  slicing; testable acceptance criteria; Definition of Ready/Done;
  dependencies/spikes; stable links to `REQ-*`; explicit human approval fields.
- Sizing uses T-shirt sizes `XS`, `S`, `M`, `L`, `XL`, or `unestimated`, with
  confidence/uncertainty anchors (no story points). Stories marked `XL` or
  spanning multiple outcomes must be split/proposed for splitting before write.
- Reports rubric failures/open questions before writing; no self-approval.

### `/build-project-plan`

- Inputs: approved/draft requirement and user-story IDs, release/version
  context, existing `MS-*`/`ITER-*` IDs for update.
- Writes: `wiki/project-plan/MS-*.md` and `ITER-*.md` pages plus own index rows;
  proposes cross-links/backlinks in an impact summary.
- Applies dependency and cross-coupling analysis; structures milestones ->
  session-sized bounded iterations -> releases; records exit criteria and
  verification per slice; records risks/buffers and assumptions.
- Preserves approved content and IDs; proposes diffs/impact reports rather than
  silent rewrites; cannot mark human approval.

### `/build-design`

- Inputs: requirement/story/plan IDs, existing `DESIGN-*`/`ADR-*` IDs for
  update, constraints from `docs/agent-policy.md` and existing architecture
  docs.
- Writes: `wiki/architecture-design/DESIGN-*.md` and/or `ADR-*.md` pages plus
  own index rows; proposes upstream links in an impact summary.
- ADR-style content: context, options considered, decision, consequences,
  invariants, security, UX, testing/verification, related IDs.
- Preserves approved content/IDs; records trade-offs and rejected options;
  never silently rewrites upstream artifacts or marks human approval.

## 6. Impact summary and write protocol

Before any wiki write (create or update), the command prints an impact summary:
1. Target page path and new/updated ID (and any new ID allocation).
2. Proposed content diff or draft outline.
3. Upstream/downstream links to add/change and any reciprocal backlink edits
   needed on other pages (explicitly marked for confirmation).
4. Status/approval metadata changes (commands never set approval).
5. Staleness/conflict findings against source-of-truth documents.
6. Open questions/rubric failures and which write behavior needs human approval.

Write behavior:
- Commands print the impact summary and stop before any write; confirmation must
  be an explicit human response in a subsequent turn and is never inferred from
  the initial request or a one-shot approval.
- New draft page: write only after that confirmation; never modify unrelated
  pages. Write the page first, then its own index row, then re-read/show the
  resulting diff. Do not auto-commit. If the second write fails or is
  interrupted, report the partial state and leave changes visible for human
  review; git history is the recovery path.
- Update existing page: show diff; preserve approved sections/IDs unless the
  human explicitly approves each change. Rely on normal git history (and
  explicit backups where a deterministic scaffold replaces a custom file) for
  recovery. Re-running with no content/metadata change produces no write,
  backup, or spurious diff.
- Cross-artifact changes (backlinks, superseded IDs, status changes): apply only
  after explicit human confirmation, one artifact at a time. No silent
  cross-artifact rewrites.
- Python scaffold writes use existing L0 atomic-write/backup utilities
  (`fsutil`); no custom transaction framework is required for agent-run command
  templates.
- A human approval record is captured in the page/PR/design record/checklist by
  the human; commands may only add a reference to an already-recorded approval.

## 7. Setup scaffold contract (implemented in M4.1)

- Setup scaffolding creates missing `wiki/` directories, `wiki/index.md`, and
  page templates idempotently. Re-running with no changes produces no diffs or
  backups.
- Existing custom files are backed up before replacement by default; customized
  pages/indexes are never silently overwritten. `--skip-customized` preserves
  customized files unchanged and skips their backups. Unrelated custom files and
  directories under `wiki/` are preserved. File-vs-directory collisions fail
  cleanly before any write.
- Install defaults follow §5: `setup-vibe.sh` installs `workflow` only by
  default and adds wiki scaffold only with `--install-practices` (minus wiki
  when `--no-wiki`); `guard-project.py` refresh and `--install-commands` include
  non-wiki practices and add wiki scaffold/commands with `--install-wiki`;
  `setup-handoff.sh` and `global-handoff-setup.sh` install only `handoff` tagged
  commands and do not create wiki scaffold. Conflicting `--no-wiki`/
  `--install-wiki` flags fail cleanly.
- Register the four wiki commands through `vibe_toolkit/catalogs.py` with the
  group/tag metadata from §5 and ship root templates; validate all required
  templates before writing and missing templates fail cleanly with no partial
  install.
- Setup/guard does not create approvals, content artifacts, or auto-populate
  requirements; it only creates empty scaffold/template pages.

## 8. Catalog, discoverability, security, and context budget

- Catalog entries include the `group` (`workflow`/`practices`) and tag/marker
  metadata from §5, and root templates carry the same simple frontmatter
  `description` format as existing commands; installation uses the single
  catalog path and existing collision/backup behavior.
- Discoverability: README/getting-started/docs/commands tables list the four
  wiki commands under `practices`, their read-only/confirm-write behavior, and
  the `setup-commands.sh` power-user selector; help/CLI side effects do not
  imply automatic wiki writes.
- Security: wiki commands inherit `docs/agent-policy.md`; never read/write
  outside the workspace without explicit approval, never store secrets in wiki
  pages, and remain advisory (no self-approval or silent policy weakening).
- Context budget: commands read only `wiki/index.md` plus relevant linked
  pages/diffs. Never auto-load or glob the whole `wiki/` tree, never add `wiki/`
  to always-loaded instructions, and summarize/quote only needed excerpts for
  impact summaries. Handle pages on demand via explicit IDs/links.

## 9. Maintenance and handoff integration contract (implemented in M4.3)

- Deterministic checks (demand-driven, not a new framework): index completeness,
  ID uniqueness/immutable references, link reciprocity, and staleness versus
  source/provenance. These may later reuse the M3 generic gate if justified.
- `/handoff` may include lightweight wiki-impact pointers to relevant page IDs
  and proposed updates, without editing wiki pages automatically.
- `/resume` references only wiki pages relevant to the active task, never
  full-wiki dumps or automatic rewrites.

## 10. Acceptance criteria for M4 implementation

- Single `wiki/` scaffold and four commands installed through the catalog/setup
  and covered by tests; collision/backup behavior preserves customizations.
- Catalog grouping/tags (`workflow`/`practices`; `handoff`/`wiki` markers),
  corrected install defaults per §5 (`setup-vibe.sh` workflow-only default with
  `--install-practices`/`--no-wiki`; guard with `--install-wiki`; handoff
  scripts handoff-only), and `setup-commands.sh` granular selectors/list/
  validation are tested and documented across installers.
- Restricted stdlib metadata parser/serializer, index table, and `## Links`
  format are deterministic and covered by round-trip/malformed fixtures.
- Write protocol requires subsequent-turn confirmation, ordered page/index writes
  with post-write verification, no auto-commit, visible partial state, and
  idempotent unchanged re-runs; scaffold uses atomic/backup utilities.
- Requirements/stories/plan/design artifacts use stable IDs, backlinks,
  lifecycle statuses, provenance, and create-or-update upserts.
- Story rubric/T-shirt sizing and explicit human approval are enforced by
  command procedure; commands cannot self-approve.
- Plan dependency/impact analysis, source-of-truth conflict reporting, and
  handoff/resume wiki pointers work without automatic cross-artifact rewrites
  or full-wiki context loading.
- Out-of-scope extensions stay postponed until demonstrated demand and remain
  command-first, human-approved, and compatible with L0/L1 layering.

## Review record

- Independent design review: 2026-12-19 (separate reviewer; author rationale
  not treated as evidence). Resolved decisions: two catalog groups
  (`workflow`/`practices` with `handoff`/`wiki` tags), restricted stdlib
  metadata format/parser, low-cost write protocol, normative index/link
  schemas, draft-only ID reallocation, and canonical provenance base/dirty
  fields.
- Follow-up decision 2026-12-19: corrected installer defaults (`setup-vibe.sh`
  workflow-only by default, guard workflow + non-wiki practices, handoff scripts
  handoff-only) and added `setup-commands.sh` granular power-user contract.
- Independent review of M4.1/M4.2/M4.3 implementation: Samir Kamerkar,
  2026-12-19 (reviewed branch `feat/v2-m4.2-m4.3-wiki` / commit series and
  split M4 PRs #98–#101). Resolved review decisions: explicit `Sources` links
  added to the canonical link contract and `/analyse-requirements`; metadata
  `supersedes` accepted as sufficient evidence for superseded status for now.
- Explicit deferral 2026-12-19: open review finding 1 (staleness checks do not
  yet detect uncommitted linked-source changes) deferred by Samir Kamerkar for
  follow-up; no change made in this PR series.

## Approval record

Human review/approval recorded before implementation:

- Approver: Samir Kamerkar
- Date: 2026-12-19
- Evidence/link: Independent design review record above (2026-12-19); approval
  provided in review session
