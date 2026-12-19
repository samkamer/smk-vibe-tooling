---
description: Analyse raw requirements into a structured draft wiki REQ page with impact summary and no self-approval
---
Turn the user's raw requirements input into a draft requirements artifact in the
project wiki. This command is read-only until the user confirms writes: inspect,
analyse, and show an impact summary first; never edit files before explicit
human confirmation in a subsequent turn.

## Constraints

- Inherit `docs/agent-policy.md`: never read/write outside the workspace without
  explicit approval, never store secrets in wiki pages, and never weaken policy.
  Treat source-of-truth documents (`SPEC.md`, `docs/agent-policy.md`,
  `docs/engineering-practices.md`, `docs/v2-architecture-review.md`,
  `docs/commands.md`) as authoritative; report conflicts instead of rewriting
  them.
- Context budget: read only `wiki/index.md`, the target/relevant linked wiki
  pages, and needed source excerpts. Never glob or auto-load the whole `wiki/`
  tree; quote only required excerpts in the impact summary.
- Never mark `status: approved`, populate approval fields, invent evidence, or
  self-approve. Only a human review/PR/design record/checklist can record human
  approval; commands may only reference an already-recorded approval.
- Never silently rewrite upstream artifacts or unrelated wiki/index rows.

## Procedure

1. **Find target and context.** Read `wiki/index.md`; identify an existing
   `REQ-*` ID/target path for an update or allocate the next unused `REQ-###` ID
   under `wiki/requirements/` for a new artifact. Read only the relevant linked
   pages. Report the allocation.
2. **Preserve raw wording.** Keep the user's original request verbatim in a
   distinct `## Raw input` section. Put interpretations separately under
   `## Clarifications`, `## Constraints`, and `## Open questions`. Do not invent
   answers to missing requirements; record unknowns as explicit open questions.
3. **Draft the page** at `wiki/requirements/REQ-###.md` with canonical front
   matter (`status: draft`; `provenance.command: /analyse-requirements`;
   `provenance.base`: git commit SHA or `null`; `provenance.dirty`: boolean;
   `approval.required: true`; `approved_by`/`approved_at`/`evidence: null`;
   `supersedes: null` unless explicitly set by a human-approved supersession).
   Required content sections: `## Raw input`, `## Clarifications`,
   `## Constraints`, `## Problem/goal`, `## Actors`, `## Scope/non-goals`,
   `## Acceptance intent`, `## Open questions`, `## Links`.
   Use typed relative links in `## Links` per the canonical link format:
   `Upstream`/`Downstream`/`Supersedes`/`Superseded by` for wiki artifacts, and a
   `Sources` bullet for source-of-truth/input documents using relative workspace
   paths (for example, a `Sources` entry pointing to `../../SPEC.md` from a page
   under `wiki/requirements/`).
4. **Self-check before writing.** Verify the required fields above, provenance,
   open questions, wiki links, and `Sources` links to source inputs are present;
   flag secrets or source conflicts.
   A failed rubric check blocks the write unless the human explicitly requests a
   draft with the listed failures recorded.
5. **Show an impact summary and stop.** Include: target path/new or updated ID;
   proposed draft content/diff; links to add/change and any proposed reciprocal
   backlinks on other pages (marked for confirmation); status/approval metadata
   changes (never approval); staleness/conflict findings; open questions/rubric
   failures and what needs human approval.
6. **Write only after explicit confirmation in a subsequent turn.** Write the
   page first, then update only its own row in `wiki/index.md`, then re-read/show
   the resulting diff; do not auto-commit. If the second write fails or is
   interrupted, report partial state and leave it visible for human review; git
   history is the recovery path. On updates, show the diff and preserve approved
   sections/IDs unless the human explicitly approves each change. Re-running with
   no content/metadata change must not write, back up, or create a diff.
