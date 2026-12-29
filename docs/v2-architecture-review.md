# v2 Architecture Review

- **Phase:** `v2 transition`
- **Trigger:** OpenCode v2 compatibility work (gates implementation of M2)
- **Status:** approved; M2–M4.3 implemented (M4 in v2.1.0); M3.0 conditional/unversioned; M4.4 postponed
- **Post-2.1 cleanup:** 2.1.x maintenance line, additive 2.2.0 bridge, and v3.0.0 breaking cleanup via `v3.0.0-rc.N`; tracked in [docs/plans/v3-cleanup-plan.md](plans/v3-cleanup-plan.md)
- **Scope:** toolkit architecture, layering, language choice, backport and lifecycle policy

## 1. Context

The toolkit grew from a set of standalone scripts into a process-composed setup
flow. OpenCode v2 forced a compatibility split:

- `release/1.x` (v1.3.0, released): OpenCode v1 only; on v2, read-only and
  `--dry-run` are allowed, real writes are blocked, and users are told to upgrade.
- `main` (2.2.0, pending release): OpenCode v2-native while remaining compatible with
  OpenCode v1.19.6+.

The architectural goal is a pyramid: each capability is independently runnable
for expert users, higher layers compose lower layers, and no logic is duplicated.
That goal is sound but is not consistently met today.

## 2. Current-state evidence

**What works**
- `setup-vibe.sh` composes `recommend-models.py`, `guard-project.py`,
  `setup-model-choices.sh`, and `global-handoff-setup.sh`.
- `setup-model-choices.sh` delegates to the legacy script.
- `opencode_config.py`, `opencode_sessions.py`, and `toolkit_version.py` are
  genuine shared lower layers, reused by `recommend-models.py` and
  `show-model-setup.py`.

**Where the pyramid breaks**

| Capability | Implementations today | Problem |
| --- | --- | --- |
| Config resolve/validate | `guard.validate_config_text`, `opencode_config.validate_config_with_opencode_cli`, `select...validate_generated_config`, inline in `setup-global`, inline in `setup-vibe` | five copies; no single capability |
| JSONC parse + merge | `opencode_config`, `guard-project`, embedded in `setup-global` | duplicated algorithms |
| Command install | `setup-handoff.sh`, `global-handoff-setup.sh`, `guard.install_commands` | three copies; `setup-vibe` bypasses `setup-handoff.sh` |
| Backup naming | three shell scripts + guard/`opencode_config` | four variants |
| Model extraction | `opencode_config.extract_configured_models` vs local copy in `show-model-setup` | duplicated logic |
| Permission ownership | `guard-project` + `setup-global` template | blurred; GitHub issue #40 |
| Base-layer reuse | `guard-project` does not import `opencode_config` | layering violation |

Root cause: tools are process-composed but not library-composed. Higher layers
call CLIs, then re-implement helpers instead of importing them.

OpenCode v2 probe findings that constrain the design:
- `opencode debug config --pure` was removed (`Unrecognized flag`).
- `debug config` returns a JSON array of configuration **sources** with `info`
  blocks, not a resolved config dict; it is server-backed.
- The v1.3.0 gate correctly blocks writes on v2 and allows dry-run previews.

## 3. Target architecture

Python-first with thin shell wrappers. Python >= 3.10, standard library only.
Windows is explicitly not a goal; snap and tarball remain Linux-first.

```text
vibe_toolkit/
  version.py       # reads VERSION
  config_io.py     # JSONC; v1/v2 resolve + validate; sole owner of debug config
  fsutil.py        # backups, safe writes, atomic replace
  catalogs.py      # model + command catalogs (single sources)
  sessions.py      # read-only SQLite helpers
  guard.py         # permission policy only
  models.py        # model selection/config only
  commands.py      # command installation (--local/--global)
  setup.py         # setup-vibe orchestration
```

Layers:
- **L0:** shared libraries above; no imports from L1/L2.
- **L1:** independently runnable capabilities; imports L0 and may acyclically reuse
  other L1 modules (same-level reuse); no imports from L2.
- **L2:** composers (`setup-model-choices`, `setup-vibe`); orchestration only.

Public L1 filenames are preserved as thin wrappers so expert workflows and
snap/tarball entrypoints stay stable: `recommend-models.py`, `guard-project.py`,
`show-model-setup.py`, `active_compute_time.py`, `compare_opencode_runs.py`,
`select-openrouter-models-optimized-for-cost.py`, `setup-model-choices.sh`,
`setup-handoff.sh`, `global-handoff-setup.sh`, `setup-vibe.sh`.

## 4. Hard contract (CI-enforced)

- L0 imports nothing from L1/L2; L1 imports L0 and may acyclically reuse other
  L1 modules; L1 imports nothing from L2; L2 composes L0/L1.
- Exactly one implementation of JSONC parse/merge, config resolve/validate,
  backup naming, and the command file list.
- No `opencode debug config` call outside `config_io`.
- One permission owner (`guard`) and one model-config owner (`models`); resolves
  issue #40.
- Public wrapper compatibility tests cover `--help`, `--version`, and exit codes.
- Architecture tests enforce the import graph and forbid duplicate helpers.

## 5. Language decision

Keep Python for logic and orchestration; keep shell only for bootstrap,
packaging, and thin launchers.

- Performance is dominated by network, SQLite, and `opencode` subprocess startup,
  not by shell vs Python. Consolidation and caching matter more than language.
- Python removes the shell/Python duplication, enables Ruff/typing/pytest, and
  makes the hard contract enforceable.
- Bash-only is rejected (JSON, SQLite, HTTP, testing). Node/TypeScript is rejected
  (adds a runtime for no performance need). Go/Rust is rejected (no bottleneck;
  extra toolchain and slower iteration).

## 6. Backport policy (`release/1.x`)

Backport only:
- security, correctness, or data-loss fixes;
- OpenCode-v1 compatibility regressions;
- small, low-risk behavior-preserving fixes.

Never backport:
- the `vibe_toolkit/` package, layering changes, or hard-contract tests;
- the `setup-vibe` Python rewrite;
- catalog/fsutil modules or the architecture review.

Fix v1 bugs in the legacy code directly. Do not cherry-pick refactor commits.

## 7. Lifecycle

- v1 line EOLs when **both** conditions are met, **whichever is later**:
  3 months since v2.0.0 reached snap stable, and two v2 minor releases shipped
  (v2.1, v2.2).
- At EOL: archive `release/1.x`, stop its CI, retire v1 snap/tarball artifacts,
  update docs.
- Snap path: v2.0.0 to `edge`, promote to `stable` after the 2-week soak plus
  green v1/v2 CI matrix and manual smoke. v1 remains available by tarball until EOL.

## 8. M2 execution plan (on `main` only)

- **M2.0** Package skeleton; write this review; bring `--major` and the `VERSION`
  audit from `release/1.x` (not the gate). **Checkpoint for user review.**
- **M2.1** `config_io` v1/v2 resolver; migrate guard/model setup; fix v2 handling.
- **M2.2** Split models vs permissions; single permission owner (#40).
- **M2.3** Consolidate command installation; L1 wrappers. Keep a single
  catalog/installer so new command templates are additive data, not code
  changes in multiple setup paths. When adding a command, compare it against
  existing project/user commands in `.opencode/commands` (including customized
  files) and OpenCode-provided/built-in commands available to the runtime or
  documented by the toolkit; detect name/description collisions, never silently
  overwrite user customizations (backup/ask), and record precedence/limitations
  when runtime enumeration is unavailable.
- **M2.4** Rewrite `setup-vibe` fully in Python; shell becomes a thin wrapper.
  Compose the command catalog and L0/L1 modules rather than hardcoding command
  template lists.
- **M2.5** Dockerfile for OpenCode v2; CI matrix real v1.19.6 + latest v2 with
  isolated HOME and `--standalone`; architecture tests. Make architecture tests
  discover package modules and public L1 wrappers generically so later modules
  need only additive expectations.
- **M2.6** Docs/release notes; verify `release/1.x` remains unaffected. Ship the
  v2.0 command-first practice layer: add `review-design.md`, `review-code.md`,
  and `ux-review.md` templates through the single command catalog; document the
  simple user-authorable command format under `.opencode/commands`; update
  guard/setup `--install-commands` additively with idempotent install and
  policy-version tests. Review prompts challenge assumptions, failure modes,
  spec deviations, and test gaps and distinguish self-review from independent
  review. The UX prompt covers accessibility, keyboard/screen-reader use,
  loading/empty/error states, copy/i18n, permissions/consent, and docs; UX is
  evidence-required with human approval (initially via PR/design
  record/checklist, not an auto-score). Document coverage minimums as native
  CI/test-tool configuration.   Include the policy/template drift fix: synchronize `policy_version` and access
  constraints across `docs/agent-policy.md`, root command templates, installed
  `.opencode/commands/` copies, and `POLICY_VERSION` in `guard-project.py`. No
  L0/L1 gate framework, policy schema, parser, or registry in v2.0.
- **M2.7 (v2.0.1 maintenance)** Post-v2.0 adoption hardening from dogfooding:
  native CI coverage baseline plus secret/dependency scans (#67); `.github/CODEOWNERS`
  and manual branch/tag-protection checklist for sensitive paths (#68); schedule
  removal of deprecated installer/legacy flags with migration notice (#69). Keep
  M3 conditional and M4 project-wiki scope unchanged.

Engineering-practice tooling is phased across releases. v2.0.0 includes the
low-cost command-first review/UX practice layer within M2.0-M2.6 (M2.3/M2.6),
with no evidence/gate framework. M3 remains conditional and unversioned until
dogfooding proves the need: the thin evidence/gate layer is added only if
command-first practices prove insufficient, and demand-driven extensions remain
postponed. M4 project-wiki work is separate and targets v2.1.0 (M4.0–M4.3);
M4.4 extensions remain postponed.

## 9. M3 execution plan (conditional, unversioned)

- **M3.0: thin evidence/gate layer (conditional, unversioned until dogfooding justifies it).**
  If command-first practices prove insufficient, add one small policy file
  mapping path globs to required practice IDs and one generic evidence record
  with fixed generic types: review findings/dispositions, checklist evidence,
  and threshold metric. Include base/head or diff-fingerprint staleness,
  waiver/deferral owner+expiry, and human-approval fields. Add one L1
  `practice-gate.py` (`status`, `validate`, `gate`, `init`) and optional CI
  invocation. Users add practices via policy plus command template using the
  generic evidence types (no Python). Coverage native CI remains authoritative;
  the gate may consume a normalized metric/status but does not execute tests,
  run commands from policy, or own report parsers. No per-practice L0 adapters
  or registry.
- **M3.1: demand-driven extensions (postponed until justified).**
  Manifest-driven custom practice definitions, per-practice L0
  adapters/registries, report-specific coverage parsers, and a broader public
  extension API are postponed. Add them only after multiple concrete custom
  practice/report-format use cases demonstrate need; if introduced, version the
  public format and preserve deterministic, model-free gate behavior and L0/L1
  layering/no-duplication rules.

## 10. M4 execution plan (v2.1.0 project-wiki, design + implementation)

Project-wiki work is separate from M2/M3. It uses one committed `wiki/` tree
(a single project wiki with page groups, not four wikis) and command-first
templates; no deterministic gate framework is required initially. M4.0–M4.3
target v2.1.0; M4.4 remains postponed.

- [x] **v2.1.0 / M4.0: design and contracts (design milestone only).** Finalize the
  single-wiki structure: `wiki/index.md` plus `requirements/`, `user-stories/`,
  `project-plan/`, and `architecture-design/` page groups; stable IDs (`REQ-`,
  `US-`, `MS-`/`ITER-`, `DESIGN-`/`ADR-`), bidirectional links, lifecycle
  statuses (`draft`/`approved`/`stale`/`superseded`), approval/provenance
  metadata, and source-of-truth boundaries against `SPEC.md`,
  `docs/agent-policy.md`, `docs/engineering-practices.md`, and
  `docs/v2-architecture-review.md`. Define create-or-update command contracts
  for `/analyse-requirements`, `/build-user-stories`, `/build-project-plan`, and
  `/build-design`; impact summaries with no silent cross-artifact rewrites;
  setup scaffold behavior; catalog metadata/discoverability; and security/
  context-budget rules. No implementation.
- [x] **v2.1.0 / M4.1: wiki scaffold, requirements, and user stories.** Add
  idempotent setup scaffolding for the `wiki/` tree/indexes/templates (back up
  existing custom files; allow opt-out) and register the wiki commands through
  the single command catalog. Implement `/analyse-requirements` (preserve raw
  user wording separately from clarifications/constraints/open questions; no
  self-approval) and `/build-user-stories` (create-or-update) with a concrete
  rubric: required fields, INVEST, vertical slicing, testable acceptance
  criteria, Definition of Ready/Done, dependencies/spikes, stable ID links to
  `REQ-*`, and human approval. Use T-shirt sizing (`XS`-`XL`) with
  confidence/uncertainty anchors instead of story points; allow `unestimated`;
  split `XL`/multi-outcome stories. Commands self-check the rubric and report
  failures/open questions before writing.
- [x] **v2.1.0 / M4.2: project-plan and architecture-design upserts.** Implement
  `/build-project-plan` (create-or-update) applying dependency/cross-coupling
  analysis, milestones -> session-iterations -> releases, exit criteria and
  verification, risks/buffers, and session-sized bounded slices; and
  `/build-design` (create-or-update) recording architecture/design decisions
  and ADR-style context/options/consequences/invariants/security/UX/testing,
  linked to requirement/story/plan IDs. Both preserve approved content and IDs,
  propose diffs/impact reports, and never silently rewrite upstream artifacts or
  mark human approval themselves.
- [x] **v2.1.0 / M4.3: maintenance and handoff integration.** Add wiki index/ID/link/
  staleness checks and lightweight `/handoff` wiki-impact pointers plus
  `/resume` references to only relevant wiki pages; keep the wiki on demand and
  never auto-load/auto-rewrite it. Deterministic validation is demand-driven and
  may later reuse the M3 generic gate rather than a new framework. (Deferred:
  uncommitted linked-source staleness detection explicitly deferred 2026-12-19.)
- [ ] **post-v2.1.0 / M4.4: demand-driven extensions (postponed).** Optional deterministic
  wiki checks/gate integration, richer template/index automation, or migration
  helpers are added only if dogfooding proves need; preserve command-first
  simplicity, human approval, and L0/L1 layering.

## 11. Risks

- Refactor breadth: migrate wrapper-first, one capability at a time, keep tests
  green at every step.
- Package path changes break tarball/snap: update `build_release_tarball.sh` and
  `snapcraft.yaml`, preserve the `tools/` layout.
- `debug config` is server-backed in v2: one call per operation, cache results,
  use `--standalone` and isolated state in tests.
- Public CLI drift: parity tests on every wrapper.
- Premature framework cost: do not build manifests/registries/adapters before
  dogfooding proves the need; avoid duplicating native coverage thresholds
  or platform review approval.
- Command-first practices are advisory: do not present them as enforced gates
  until a future M3 evidence/gate layer exists; keep installed templates and
  policy version synchronized.
- Command collisions/overwrites: compare new commands against existing
  user-added and OpenCode-provided commands; never silently overwrite
  customized commands; document precedence and limitations when built-ins
  cannot be enumerated.
- Wiki staleness/bloat/authority (M4): keep `wiki/index.md` small, pages
  on-demand and linked to canonical sources; preserve raw requirement wording,
  stable IDs/backlinks, citations, and human/PR review; no self-approval,
  secrets/session state, or handoff-driven wiki rewrites.
- Agile/planning overhead (M4): use concrete story/plan rubrics, T-shirt size +
  confidence anchors (no story points/false precision), bounded session slices,
  and avoid ceremony or over-detailed long-range plans.
- Practice-gate gaming (future M3): validate freshness, dispositions, thresholds,
  and human approval fields, but rely on platform review/CODEOWNERS for true
  independence; do not present deterministic checks as proof of qualitative
  review/UX quality. Changing thresholds, exclusions, or waivers is a loosening
  and requires explicit human approval.

## 12. Success criteria

- All existing tests pass on `main` and `release/1.x`.
- Architecture tests fail on any duplicated helper, reverse import, or direct
  `debug config` call.
- The five duplicated capabilities have exactly one implementation each.
- v1.19.6 and v2.5.1 both pass the setup/guard/model smoke flow.
- v2.0.0: review/UX command templates and the user-authorable command format
  docs are installed through the single catalog and tested; command additions
  detect/report collisions with existing user/OpenCode commands without
  silently overwriting customizations; no evidence/gate framework is required
  for release.
- v2.0.1 (M2.7 maintenance): guard v2 legacy config migration, accurate CLI/guide
  documentation, native CI coverage/secret/dependency checks, CODEOWNERS and
  branch-protection checklist, and v3.0.0 deprecation removal schedule documented.
- M3.0 (if built, unversioned): the thin generic gate is layered,
  model-free/deterministic, and rejects missing/stale review or UX evidence,
  missing required human approval, and configured threshold failures without
  per-practice adapters or duplicate config/parser owners; a new
  instruction-only practice needs no new code.
- M3.1 extensions are added only after demonstrated demand and remain
  deterministic and compatible with the L0/L1 hard contract.
- [x] v2.1.0 / M4: the single `wiki/` scaffold and four wiki commands are installed
  through the catalog/setup; requirements/stories/plan/design artifacts use
  stable IDs/backlinks and create-or-update upserts; story rubric/T-shirt sizing
  and human approval are enforced by command procedure; plan dependency/impact
  analysis and handoff/resume wiki pointers work without automatic
  cross-artifact rewrites or full-wiki context loading.
- [ ] post-v2.1.0 / M4.4 extensions are added only after demonstrated demand and remain
  command-first, human-approved, and compatible with the L0/L1 hard contract.

## 13. M2.8 remediation execution plan (v2.0.2)

Post-v2.0.1 architecture and documentation remediation from the two-layer review
(L0/L1/L2 layering and user documentation). Tracked in independent GitHub
milestone `M2.8 — v2.0.2 remediation` (extends the closed M2 maintenance line
without reopening M2).

- **MD1 (#81):** Establish canonical documentation ownership: compatibility and
  version facts in `docs/compatibility.md`, access policy in
  `docs/agent-policy.md`, command catalog/extensibility in `docs/commands.md`;
  other docs link instead of duplicating mutable facts.
- **MD2 (#75):** Fix user-facing factual/instruction errors: minimum OpenCode
  version contradiction, v2 external-directory default, incomplete Quickstart
  command catalog copy, nonexistent global uninstall guidance, and README
  existing-project side effects.
- **MD3 (#76):** Update the layer contract: L1 may import L0 and acyclically reuse
  other L1 modules; L1 must not import L2; align architecture tests/docs and
  record/remove false compliance claims for legacy root wrappers as appropriate.
- **NH1 (#82):** Restructure docs: README landing page, `docs/quickstart.md`
  true 5-minute quickstart, `docs/user-guide.md` full guide content; update
  links, packaging, install docs, discoverability, and contributor extensibility
  guidance (UX-6/UX-7).
- **NH2 (#79):** Move read-only session SQLite helpers from
  `opencode_sessions.py` into `vibe_toolkit/sessions.py`; keep legacy shim;
  update imports/tests.
- **NH3 (#83):** Consolidate model catalog and legacy config ownership: move
  `CANDIDATE_MODELS`/`MODEL_TIERS` and remaining helpers into package L0 owners
  or thin shims; align `models.py` defaults and tests.
- **NH4 (#80):** Harden architecture tests with an explicit transitional
  allowlist for root scripts, L1→L1 cycle-safe reuse, and session/model-catalog
  single-owner checks.

Deferred/no-action items from the same review are recorded in §14 `M-New`.

## 14. M-New

Deferred and no-action items from the two-layer review, recorded only here; no
GitHub milestone or issues are created for this section.

Deferred:
- **DF1:** Extract large root L1 implementations (`recommend-models.py`,
  `compare_opencode_runs.py`, `show-model-setup.py`, `active_compute_time.py`,
  `guard-project.py`) into package L1 modules and make root filenames thin
  wrappers; then enable full wrapper-thinness enforcement.
- **DF2:** Consolidate duplicated project-root resolution across
  `vibe_toolkit/setup.py`, `show-model-setup.py`, and
  `setup-global-model-choices.sh`.
- **DF3:** Remove transitional architecture-test allowlist entries and legacy
  compatibility shims after NH2/NH3/DF1 complete.

No-action decisions:
- **NX1:** Do not rewrite substantive guide content; preserve/move valid sections
  into `docs/user-guide.md`.
- **NX2:** Do not implement an uninstall feature in `global-handoff-setup.sh`
  solely for documentation; document actual removal/backup restore.
- **NX3:** Do not build an M3 gate/evidence framework or additional documentation
  layers; current dogfooding does not justify it.
- **NX4:** Do not rework already-valid internal owners (`config_io` sole
  `debug config`, `guard`/`models` templates, command catalog/installer).
- **NX5:** No dedicated terminal accessibility/screen-reader evidence for CLI
  text docs now; keep those UX-review rows Unverified unless terminal UI docs
  are introduced.

## 15. Post-2.1 cleanup plan

Post-2.1 cleanup is a separate execution line from the v2 architecture
milestones and is tracked in
[`docs/plans/v3-cleanup-plan.md`](plans/v3-cleanup-plan.md). Decisions:

- **Naming:** Vibe Toolkit is the formal name; `vibe` is the CLI with
  sub-commands; `vtk-` prefixes all toolkit slash commands; `vibe_toolkit`
  remains the internal Python package name.
- **Versioning:** `2.1.x` is the patch-safe maintenance line (final maintenance
  tag `v2.1.3`, branch `release/2.1`); `2.2.0` is a short-lived additive `vibe`
  bridge only; all breaking changes are reserved for `v3.0.0`, developed
  through `v3.0.0-rc.N` release candidates.
- **Platform scope:** Linux and macOS only; Windows/PowerShell portability is
  out of scope. No backward-compatibility aliases are added.
- **Lifecycle:** `1.x` and `2.0.x` are EOL/frozen; the canonical lifecycle and
  backport policy lives in [`docs/compatibility.md`](compatibility.md).
- **Documentation ownership:** existing architecture/design and user docs remain
  the behavior owners; no new full architecture or design document is written.
  The cleanup plan is a short execution/decision record only.
