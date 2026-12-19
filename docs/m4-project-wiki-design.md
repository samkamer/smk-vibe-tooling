# M4 Project-Wiki Design and Contracts (v2.4.0 / M4.0)

Status: draft (design milestone only; no implementation).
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
reuse or renumber). Once assigned, an ID is immutable and never reused even if
an artifact is superseded. Commands allocate the next unused ID per prefix
under the target group and report the allocation in the impact summary.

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
  base: <git commit or explicit reference>
approval:
  required: true
  approved_by: null      # human name/handle only
  approved_at: null
  evidence: null         # PR review, design record, or checklist link
supersedes: null
---
```

Metadata rules:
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

### `/analyse-requirements`

- Inputs: raw user request/wording, clarifications/constraints, target `REQ-*`
  ID (for update) or new ID allocation, relevant source links.
- Writes: `wiki/requirements/REQ-*.md` and only its own row in `wiki/index.md`.
- Must preserve the original user wording in a distinct `## Raw input` section,
  separate from `## Clarifications`, `## Constraints`, and `## Open questions`.
- Required fields: problem/goal, actors, scope/non-goals, constraints,
  acceptance intent, open questions, provenance, links to sources.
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
- New draft page: write only after human confirmation; never modify unrelated
  pages.
- Update existing page: show diff; preserve approved sections/IDs unless the
  human explicitly approves each change. Back up or keep enough provenance to
  recover prior content via normal git history.
- Cross-artifact changes (backlinks, superseded IDs, status changes): apply only
  after explicit human confirmation, one artifact at a time. No silent
  cross-artifact rewrites.
- A human approval record is captured in the page/PR/design record/checklist by
  the human; commands may only add a reference to an already-recorded approval.

## 7. Setup scaffold contract (implemented in M4.1)

- Setup scaffolding creates missing `wiki/` directories, `wiki/index.md`, and
  page templates idempotently. Re-running with no changes produces no diffs or
  backups.
- Existing custom files are backed up before replacement; never silently
  overwrite customized pages/indexes. `--skip-customized` behavior may reuse the
  existing catalog installer conventions.
- Wiki scaffolding is opt-outable (`--no-wiki` for flows that include it by
  default; existing-project guard refresh requires explicit `--install-wiki`).
- Register the four wiki commands through `vibe_toolkit/catalogs.py` and ship
  root templates; missing templates fail cleanly with no partial install.
- Setup/guard does not create approvals, content artifacts, or auto-populate
  requirements; it only creates empty scaffold/template pages.

## 8. Catalog, discoverability, security, and context budget

- Catalog entries and root templates carry the same simple frontmatter
  `description` format as existing commands; installation uses the single
  catalog path and existing collision/backup behavior.
- Discoverability: README/getting-started/docs/commands tables list the four
  commands and their read-only/confirm-write behavior; help/CLI side effects do
  not imply automatic wiki writes.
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
- Requirements/stories/plan/design artifacts use stable IDs, backlinks,
  lifecycle statuses, provenance, and create-or-update upserts.
- Story rubric/T-shirt sizing and explicit human approval are enforced by
  command procedure; commands cannot self-approve.
- Plan dependency/impact analysis, source-of-truth conflict reporting, and
  handoff/resume wiki pointers work without automatic cross-artifact rewrites
  or full-wiki context loading.
- Out-of-scope extensions stay postponed until demonstrated demand and remain
  command-first, human-approved, and compatible with L0/L1 layering.

## Approval record

This design requires human review/approval before implementation. Record
approver, date, and PR/design-record/checklist link here when approved:

- Approver: _pending_
- Date: _pending_
- Evidence/link: _pending_
