---
description: Create or update INVEST user stories with T-shirt sizing, rubric self-check, and explicit approval
---
Create or update user-story artifacts in the project wiki from upstream
requirements. Read-only until human confirmation: inspect, self-check, and show
an impact summary first; never write before explicit confirmation in a
subsequent turn.

## Constraints

- Inherit `docs/agent-policy.md`: no reads/writes outside the workspace without
  approval, no secrets in wiki pages, no policy weakening. Source-of-truth
  documents win over wiki content; report conflicts instead of rewriting them.
- Context budget: read only `wiki/index.md`, relevant linked `REQ-*`/`US-*`
  pages, and needed source excerpts; never glob or auto-load the whole `wiki/`.
- Commands may create/update `draft` content only. Never set `status: approved`,
  invent approval evidence, populate `approved_by`/`approved_at`, or
  self-approve. Never silently rewrite upstream artifacts or unrelated index
  rows; propose reciprocal backlinks in the impact summary.

## Procedure

1. **Find inputs and target.** Read `wiki/index.md` and the linked upstream
   `REQ-*` pages. Find an existing `US-*` ID/target path for update or allocate
   the next unused `US-###` ID under `wiki/user-stories/`. Report the allocation.
2. **Draft the page** at `wiki/user-stories/US-###.md` with canonical front
   matter (`status: draft`; `provenance.command: /build-user-stories`;
   `provenance.base`: git commit SHA or `null`; `provenance.dirty`: boolean;
   `approval.required: true`; approval name/date/evidence `null`; `supersedes:
   null` unless explicitly set by a human-approved supersession).
   Required content sections: story statement, `## Acceptance criteria` (testable
   criteria), `## Definition of Ready`, `## Definition of Done`,
   `## Dependencies/spikes`, `## Size and confidence`, `## Open questions`, and
   `## Links` (typed relative links to stable `REQ-*` IDs).
3. **Rubric self-check before writing.** Verify required fields; INVEST
   criteria; vertical slicing; testable acceptance criteria; Definition of
   Ready/Done; dependencies/spikes; stable links to `REQ-*`; human approval
   fields remain for humans. Use T-shirt sizes `XS`, `S`, `M`, `L`, `XL`, or
   `unestimated` with confidence/uncertainty anchors—no story points or false
   numeric precision. Stories marked `XL` or spanning multiple outcomes must be
   split or proposed for splitting before write.
4. **Report rubric failures/open questions before writing.** A failed rubric
   check blocks the write unless the human explicitly requests a draft with the
   listed failures recorded. Open questions may remain in a draft but must be
   clearly listed. Never invent answers or self-approve.
5. **Show an impact summary and stop.** Include: target path and new/updated ID;
   proposed draft/diff; upstream/downstream links to add/change and proposed
   reciprocal `REQ-*` backlink edits (explicitly marked for confirmation);
   status/approval metadata changes (never approval); source-of-truth
   staleness/conflict findings; rubric failures/open questions and required
   human decisions.
6. **Write only after explicit confirmation in a subsequent turn.** Write the
   page first, then update only its own row in `wiki/index.md`, then re-read/show
   the diff; do not auto-commit. Report partial state on failure and leave it
   visible; git history is recovery. On updates, show the diff and preserve
   approved sections/IDs unless the human explicitly approves each change.
   Re-running unchanged content must not write, back up, or create a diff.
