---
description: Review code changes for assumptions, failure modes, spec deviations, and test gaps
---
Review the current code changes (working tree, commit range, or PR) as a read-only
review: do not edit code or tests; report findings with evidence.

### 1. Declare review mode and scope
- State **Self-review** (author reviewing their own changes before requesting an
  independent reviewer) or **Independent review** (reviewer without the author's
  implementation assumptions). Self-review does not replace independent review or
  the human merge gate.
- Record the scope (base/head, changed paths, tests run) and cite `path:line`
  evidence for every finding. Mark anything not executed or inspected as
  **Unverified**.

### 2. Review checklist
- **Assumptions challenged:** inputs, error paths, boundary values, concurrency,
  ordering, security/least privilege, backward compatibility, and platform/version
  differences.
- **Failure modes:** partial failure, retries/idempotency, cleanup on error,
  rollback, destructive actions, and misleading partial success.
- **Spec deviations:** compare behavior and public interfaces against the linked
  issue/spec/design record; list deviations and missing compatibility updates.
- **Test gaps:** missing regression tests for the changed behavior, failure/edge
  cases, integration/compat/smoke coverage, and flaky or over-mocked tests. Verify
  coverage minimums against native CI/test-tool configuration rather than
  assuming or adding a toolkit gate framework.
- **Code quality:** clarity, duplication, dead code, docs/CHANGELOG impact, and
  whether existing checks were weakened (weakening requires explicit human approval).

### 3. Output format
1. **Mode:** Self-review or Independent review; scope and commands run.
2. **Verdict:** Approve / Request changes / Needs human decision.
3. **Blocking findings:** severity (critical/high/medium/low), `path:line`,
   evidence, impact, suggested fix or test.
4. **Non-blocking findings.**
5. **Spec deviations and test gaps** (with evidence or **Unverified**).
6. **Human decisions required** (e.g. merge approval, gate waiver, security sign-off).
