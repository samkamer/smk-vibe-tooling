# Engineering Practices & Human-in-the-Loop

policy_version: 2

This document is project-agnostic. It defines minimum guarantees and where a
human must be in the loop. Language- or stack-specific tools and owners are
proposed per project by `/adopt-best-practices`; they are not hardcoded here.

How this is enforced: `docs/agent-policy.md` is loaded via `instructions`
(instructed behavior); runtime/sandbox constraints live in the
`permission`/`permissions` block; human merge/tag gates SHOULD be enforced by the
platform's branch-protection rules and CODEOWNERS (see below).

## Core invariant
Automation may TIGHTEN guarantees; any LOOSENING (removing a check, skipping a
review, loosening a permission, disabling a gate) requires explicit human approval.

## Automated guarantees (must pass)
- Change discipline: small single-purpose changes; meaningful commits; PR flow;
  linear/protected default branch.
- Build and tests pass before merge.
- Lint/format/type-or-static analysis pass in CI (tool chosen per project).
- Behavior changes carry tests; coverage minimums are configured in the project's
  native CI/test-tool configuration (for example test-runner thresholds or a CI
  coverage job), not as a toolkit policy schema or gate framework.
- Reproducible builds: pinned dependencies/lockfiles; checksummed release artifacts.
- Secret scanning and dependency-vulnerability review; no secrets in version control.
- Packaging verified: the distributable installs/starts.
- Idempotent, safe re-runs (no spurious diffs/backups).
- Docs-as-code: usage docs, CHANGELOG, decision records, deprecation policy.
- Safe defaults: least privilege; external access asked/denied; destructive
  actions preview by default; overwrites backed up.

## Human-in-the-loop checkpoints
Who approves is defined by the project's branch-protection rules and CODEOWNERS,
not hardcoded here.
- Merge approval (a human reviews the diff before merge).
- Release approval (a human signs off before tagging/publishing).
- Destructive/irreversible operations (force-push, deletion, migrations,
  global-config writes, spend over a threshold).
- Weakening safety (ties to the core invariant).
- Architecture / API-contract / deprecation decisions.
- Cost/quality tradeoffs (model/tier/selection strategy).
- Ambiguity: stop and ask; no silent scope creep.
- External data / privacy / retention decisions.
- Incident and rollback sign-off.
- Session-handoff QA: a human confirms `/handoff` and `/resume` match workspace state.
- User-experience sign-off (accessibility, keyboard/screen-reader use, states,
  copy/i18n, permissions/consent, docs): evidence is required and approval is
  recorded via PR review, design record, or checklist; no automated score.

## Recommended platform settings (manual; not enforceable in-repo)
- Require an approving review and passing status checks before merge.
- Require linear history; block force-push and deletion on the default branch.
- Protect release tags; require human sign-off before publishing.
- Use CODEOWNERS for sensitive paths and require code-owner review.
