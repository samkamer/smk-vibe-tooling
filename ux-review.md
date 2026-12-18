---
description: Evidence-required UX review covering accessibility, states, copy/i18n, consent, and docs
---
Perform an evidence-required UX review of the change or feature. This is read-only
and advisory: do not edit code/docs, and do not assign an automated numeric score.
A human must review and approve the UX outcome, recorded via a PR review, design
record, or checklist.

### 1. Scope and evidence
- Identify the user flows, platforms, and affected files/URLs reviewed.
- Every checklist judgement must cite evidence: screenshots or short recordings,
  keyboard-walkthrough notes, screen-reader transcript/notes, DOM or accessibility
  test output, design/PR links, or `path:line`. If evidence is missing, mark the
  item **Unverified** and treat it as a review gap, not a pass.
- Record the human approver and decision location/date placeholder; an automated
  pass or a score is never approval.

### 2. Required coverage checklist
- **Accessibility:** semantic structure, contrast, focus visibility, touch targets,
  zoom/reflow, reduced motion, and alternative text.
- **Keyboard and screen reader:** full keyboard operability, logical focus order,
  no focus traps, discoverable shortcuts, accessible names/roles/live regions,
  and screen-reader announcements.
- **States:** loading, empty, error, offline/partial, permission-denied, disabled,
  retry/recovery, and destructive-action confirmation.
- **Copy and i18n:** clear actionable error messages, consistent terminology,
  localization readiness (no hardcoded strings, pluralization/date/number formats,
  RTL/long strings), and user-facing docs wording.
- **Permissions and consent:** least privilege, explicit consent before sensitive
  actions, plain-language disclosure, revocation/opt-out, and data-retention clarity.
- **Documentation:** user/help docs, setup/upgrade steps, accessibility statement,
  changelog, and known limitations.

### 3. Output format
1. **Scope and evidence reviewed.**
2. **Coverage table:** checklist item -> Pass / Fail / Unverified -> evidence.
3. **Findings:** severity, affected flow, evidence, user impact, recommendation.
4. **Human approval record:** PR/design record/checklist link, approver, date, and
   any accepted risks. No automated score or self-approval.
