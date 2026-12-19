---
description: Create or update architecture/design and ADR wiki pages with trade-offs, invariants, and explicit approval
---
Create or update architecture/design artifacts in the project wiki from
requirements, stories, plan, and constraints. Read-only until human
confirmation: inspect, analyse, and show an impact summary first; never write
before explicit confirmation in a subsequent turn.

## Constraints

- Inherit `docs/agent-policy.md`: no reads/writes outside the workspace without
  approval, no secrets in wiki pages, no policy weakening. Read constraints from
  `docs/agent-policy.md` and existing architecture docs (e.g.,
  `docs/v2-architecture-review.md`, `SPEC.md`); source-of-truth documents win
  over wiki content—report conflicts instead of rewriting them.
- Context budget: read only `wiki/index.md`, relevant linked requirement/story/
  plan/design pages, and needed source excerpts; never glob or auto-load the
  whole `wiki/`.
- Commands may create/update `draft` content only. Never set `status: approved`,
  invent approval evidence, populate `approved_by`/`approved_at`, or
  self-approve. Preserve approved content and IDs; record trade-offs and
  rejected options; never silently rewrite upstream artifacts.

## Procedure

1. **Find inputs and targets.** Read `wiki/index.md`, relevant linked `REQ-*`/
   `US-*`/plan pages, `docs/agent-policy.md`, and referenced architecture docs.
   Find existing `DESIGN-*`/`ADR-*` IDs/target paths for updates or allocate the
   next unused ID under `wiki/architecture-design/`; report allocations.
2. **Draft page(s)** at `wiki/architecture-design/DESIGN-###.md` and/or
   `ADR-###.md` with canonical front matter (`status: draft`;
   `provenance.command: /build-design`; `provenance.base`: git commit SHA or
   `null`; `provenance.dirty`: boolean; approval fields `null`; `supersedes:
   null` unless explicitly set by human-approved supersession).
   Required ADR-style sections: context, options considered, decision,
   consequences, invariants, security, UX, testing/verification, related IDs,
   and typed relative `## Links` to upstream/downstream IDs.
3. **Self-check before writing.** Verify required sections, linked IDs,
   invariants, security/UX/testing coverage, policy alignment, and that
   approved content/IDs are preserved. Flag missing inputs, source-of-truth
   conflicts, or rubric failures before writing; block the write unless the
   human explicitly requests a draft with listed failures recorded.
4. **Show an impact summary and stop.** Include: target paths and new/updated
   IDs; proposed draft(s)/diff; upstream/downstream links and proposed reciprocal
   edits on other pages (explicitly marked for confirmation); status/approval
   metadata changes (never approval); source-of-truth/staleness conflicts; open
   questions/failures and required human decisions.
5. **Write only after explicit confirmation in a subsequent turn.** Write the
   page(s) first, then update only their own rows in `wiki/index.md`, then
   re-read/show the diff; do not auto-commit. Report partial state on failure and
   leave visible; git history is recovery. On updates, show the diff and preserve
   approved sections/IDs unless the human explicitly approves each change.
   Re-running unchanged content must not write, back up, or create a diff.
