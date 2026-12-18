---
description: Review a design proposal for assumptions, failure modes, spec deviations, and test gaps
---
Review the design or architecture proposal for this change before implementation or
merge. This is a read-only review: do not edit code, config, or docs; report
findings for humans to decide.

### 1. Declare review mode and evidence
- State **Self-review** (the author is reviewing their own design) or
  **Independent review** (a separate reviewer with fresh context). Never blur the
  two: a self-review must call out assumptions not independently challenged, and
  an independent review must not treat the author's rationale as evidence.
- List the artifacts read (design doc, issue/spec, PR diff, constraints) with exact
  paths/line ranges or links. Mark anything unverified as **Unverified**.
- A review never replaces human approval for architecture, API-contract,
  deprecation, or gate-waiver decisions.

### 2. Challenge the design
- **Assumptions:** Which assumptions are load-bearing (load, concurrency, ordering,
  trust boundaries, migrations, compatibility, operator behavior)? What evidence
  supports each? What would falsify it?
- **Failure modes:** Partial failure, retries, idempotency, rollback/roll-forward,
  data loss, race conditions, resource exhaustion, security/least privilege, and
  operational recovery. How are they detected and tested?
- **Spec deviations:** Compare the proposal to the linked issue/spec and existing
  compatibility contracts. List every deviation and whether it is justified.
- **Alternatives:** Note rejected alternatives and why; flag missing decision
  records for irreversible choices.
- **Test gaps:** Identify missing unit/integration/compat/smoke tests and failure
  injection. Check whether coverage minimums are configured in native CI/test-tool
  configuration; do not invent a threshold or add a toolkit gate framework.

### 3. Output format
1. **Mode:** Self-review or Independent review, plus evidence read.
2. **Verdict:** Approve design / Request changes / Needs human decision.
3. **Blocking findings:** severity (critical/high/medium/low), evidence
   (`path:line` or missing artifact), impact, and concrete resolution.
4. **Non-blocking findings and open questions.**
5. **Spec deviations and test gaps**, each with evidence or **Unverified**.
6. **Human decisions required** (owner/approval record/date placeholder).
