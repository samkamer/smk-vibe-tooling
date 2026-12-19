---
description: Create or update project-plan milestones and bounded iterations with dependency and impact analysis
---
Create or update project-plan artifacts in the project wiki from requirements,
user stories, and release context. Read-only until human confirmation: inspect,
analyse, and show an impact summary first; never write before explicit
confirmation in a subsequent turn.

## Constraints

- Inherit `docs/agent-policy.md`: no reads/writes outside the workspace without
  approval, no secrets in wiki pages, no policy weakening. Source-of-truth
  documents win over wiki content; report conflicts rather than silently
  rewriting them.
- Context budget: read only `wiki/index.md`, relevant linked `REQ-*`/`US-*`/plan
  pages, and needed source excerpts; never glob or auto-load the whole `wiki/`.
- Commands may create/update `draft` content only. Never set `status: approved`,
  invent approval evidence, populate `approved_by`/`approved_at`, or
  self-approve. Preserve approved content and IDs; propose diffs and reciprocal/
  cross-links instead of silent cross-artifact rewrites.

## Procedure

1. **Find inputs and targets.** Read `wiki/index.md` and relevant linked
   `REQ-*`/`US-*` pages, release/version context, and existing `MS-*`/`ITER-*`
   pages for updates. Allocate next unused `MS-###`/`ITER-###` IDs as needed
   under `wiki/project-plan/` and report allocations.
2. **Analyse structure.** Apply dependency and cross-coupling analysis. Structure
   milestones -> session-sized bounded iterations -> releases; keep each
   iteration a bounded slice. Record exit criteria and verification per slice,
   plus risks, buffers, and assumptions. Flag source-of-truth conflicts in the
   impact summary.
3. **Draft pages** at `wiki/project-plan/MS-###.md` and `ITER-###.md` with
   canonical front matter (`status: draft`; `provenance.command:
   /build-project-plan`; `provenance.base`: git commit SHA or `null`;
   `provenance.dirty`: boolean; approval fields `null`; `supersedes: null`
   unless explicitly set by human-approved supersession). Required content:
   goal/scope, bounded slices or milestone scope, exit criteria, verification,
   risks/buffers/assumptions, related IDs, and typed relative `## Links`.
4. **Self-check before writing.** Verify IDs are unique/immutable, links are
   stable, dependencies are explicit, slices are session-sized, and approved
   content/IDs are preserved. Flag missing inputs, conflicts, or rubric failures
   before writing; block the write unless the human explicitly requests a draft
   with listed failures recorded.
5. **Show an impact summary and stop.** Include: target paths and new/updated
   IDs; proposed draft(s)/diff; links and reciprocal/cross-link edits proposed
   for other pages (explicitly marked for confirmation); status/approval metadata
   changes (never approval); source-of-truth/staleness conflicts; open
   questions/failures and required human decisions.
6. **Write only after explicit confirmation in a subsequent turn.** Write the
   page(s) first, then update only their own rows in `wiki/index.md`, then
   re-read/show the diff; do not auto-commit. Report partial state on failure and
   leave visible; git history is recovery. On updates, show the diff and preserve
   approved sections/IDs unless the human explicitly approves each change.
   Re-running unchanged content must not write, back up, or create a diff.
