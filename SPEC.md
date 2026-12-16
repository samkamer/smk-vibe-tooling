# SPEC: Vibe Coding Toolkit — Greenfield Setup (`setup-vibe.sh`)

- Status: Draft (awaiting implementation)
- Date: 2026-12-07
- Owner: Toolkit maintainers
- Related: `opencode_toolkit_getting_started_guide.md` §4 (Workflows by Scenario)
- Toolkit: vibe coding toolkit

---

## 1. Summary

Add one opinionated, interactive entry point, `setup-vibe.sh`, for setting up a
brand-new project with the vibe coding toolkit. On first run it should require **no flags and no prior documentation
reading**: it audits/selects models, writes `candidate_models.json`, installs guardrails,
installs slash commands, and validates the resulting config. Power users get flags for
repeat runs (e.g. switching model or command scope to global).

Scope defaults to **project-local** for both models and commands so a first-time user
does not mutate their machine-wide configuration before they understand the toolkit.

Two small, backward-compatible enhancements to existing tools are required:

- `recommend-models.py`: add `--catalog-only`, `--auto-select`, `--top`, and automatic
  no-session fallback so it can produce a saved choice file with no workload data.
- `setup-global-model-choices.sh`: add `--config <path>` so it can target a
  project-local `opencode.jsonc` (default behavior stays global).

---

## 2. Motivation / Problem

Today a greenfield user must read the guide and manually chain four tools:

`guard-project.py` → `recommend-models.py --save` → `setup-global-model-choices.sh --models-file` → command installation

This is error-prone for first-time users and has no single "dry-run, confirm, apply"
experience. Also, `recommend-models.py` hard-fails when the OpenCode DB has no sessions,
which is exactly the greenfield case, and `setup-global-model-choices.sh` can only write
the global config (there is no project-local model install path).

The vibe coding toolkit aims to streamline this for new projects: one command, sensible
defaults, friendly interaction.

---

## 3. Goals / Non-Goals

Goals:
- One command, zero required flags, for a brand-new project.
- Never silently require network: degrade gracefully (sessions → catalog → hardcoded).
- Project-local by default; global is opt-in via flags.
- Dry-run plan first, then a single interactive confirm.
- Be idempotent / re-runnable with backups.
- Keep the success output short (≤ ~10 lines).

Non-Goals (deferred):
- Team template mode (`--team-template`) — separate effort.
- A `/vibe` slash command wrapper.
- Multi-machine config sync.
- Any change to how the existing tools behave when new flags are absent.

---

## 4. Users & UX Principles

- **First-time user:** runs `./setup-greenfield.sh`, answers at most one Y/n, is ready to
  `opencode`.
- **Power user:** uses flags (`--global-models`, `--global-commands`, `--yes-apply`) on
  repeat runs.
- **Safety:** always show a consolidated plan (dry-run) before writing.
- **Predictability:** default model scope and command scope are both **local**.
- **Quiet by default:** show plan + summary only; `--verbose` streams sub-tool output.
- **Honest fallbacks:** if catalog/network is unavailable, say so clearly and proceed
  with vetted built-in defaults.

---

## 5. Deliverables

New:
- `setup-vibe.sh` — the umbrella script (bash, `set -euo pipefail`).

Modified:
- `recommend-models.py` — `--catalog-only`, `--auto-select`, `--top N`, tier map,
  auto-assignment, no-session auto-fallback, exit code `3` on catalog failure.
- `setup-global-model-choices.sh` — `--config <path>` project target.

Docs (follow-up commit):
- `opencode_toolkit_getting_started_guide.md` §4 Scenario A: add the one-command path.
- Repository layout table: add `setup-vibe.sh` row.

Tests:
- `tests/test_tooling.py`: offline unit/integration coverage (see §17).

---

## 6. CLI Specification — `setup-vibe.sh`

```
setup-vibe.sh [OPTIONS]

Options:
  -n, --dry-run            Show the consolidated plan and exit; never write.
      --yes-apply          Skip the interactive confirm and apply immediately.
      --local-models       Install model choices into the project config (default).
      --global-models      Install model choices into ~/.config/opencode/opencode.jsonc.
      --local-commands     Install handoff/resume/guard commands into .opencode/commands/ (default).
      --global-commands    Install commands into ~/.config/opencode/commands/.
      --recent N           Pass-through root-session sample size for auditing (default: 20).
      --no-zdr-ok          Pass-through to include non-ZDR models (default: ZDR only).
      --project-root PATH  Project root (default: `git rev-parse --show-toplevel` or cwd).
      --toolkit-dir PATH   Toolkit location (default: directory of this script).
  -v, --verbose            Stream sub-tool output.
  -h, --help               Show help.
```

Rules:
- `--local-models` / `--global-models` are mutually exclusive; default local.
- `--local-commands` / `--global-commands` are mutually exclusive; default local.
- `--dry-run` implies no prompt and no writes (read-only network allowed for auditing).
- `--yes-apply` applies without prompting; still prints the plan first.

---

## 7. End-to-End Flow

### 7.1 Preconditions
1. Resolve `TOOLKIT_DIR` (script dir) and `PROJECT_ROOT`
   (`git rev-parse --show-toplevel`, else cwd). Warn (don't fail) if not a git repo:
   `.gitignore` takes effect only after `git init`.
2. Require `python3`.
3. Require these files in `TOOLKIT_DIR`: `recommend-models.py`,
   `setup-global-model-choices.sh`, `guard-project.py`. If `--local-commands` also
   require the command templates (`handoff.md`, `resume.md`, `handoff-auto.md`,
   `resume-auto.md`, `guard-project.md`). If `--global-commands` also require
   `global-handoff-setup.sh`. Missing → exit `1` with the exact path.
4. `opencode` CLI optional (used only for final validation).
5. For `--global-models` or `--global-commands`: ensure `~/.config/opencode/` is writable.
   The sub-tools (`setup-global-model-choices.sh`, `global-handoff-setup.sh`) create
   missing directories automatically; non-writable paths are user errors (exit 1).

### 7.2 Model resolution (single call, internal fallback)
Run (writing to a temp file during dry-run, to the project file on apply):

```
python3 "$TOOLKIT_DIR/recommend-models.py" \
  --auto-select --top 3 [--no-zdr-ok] --recent N \
  --save <candidate-path>
```

- `--auto-select` implements the full decision tree in §8 and prints a top-3 summary plus
  assignments to stdout.
- Exit `0` → candidate file is ready.
- Exit `3` (catalog/network unavailable and no fallback possible) → umbrella writes the
  hardcoded fallback subset (§8.4) itself and prints a warning.
- Any other non-zero → exit `1`.

**Key:** The user sees the top-3 summary + assignments during the **dry-run phase** (§7.3),
so they can review model choices before confirming. On apply, recommend runs again (or the
temp file is reused; see below), and output is quiet unless `--verbose`.

Dry-run uses `mktemp` for the candidate file; on apply the **temp file is copied** to
`"$PROJECT_ROOT/candidate_models.json"` (no second network call).

### 7.3 Build the plan (dry-run of sub-tools)
1. Guard (always project-scoped):
   ```
   python3 "$TOOLKIT_DIR/guard-project.py" \
     --project-root "$PROJECT_ROOT" \
     --config "$PROJECT_ROOT/opencode.jsonc" \
     [--install-commands if --local-commands] --dry-run
   ```
2. Model install (scope-dependent):
   - local: `setup-global-model-choices.sh --config "$PROJECT_ROOT/opencode.jsonc" --models-file <tmp> --dry-run`
   - global: `setup-global-model-choices.sh --models-file <tmp> --dry-run`
3. If `--global-commands`: `global-handoff-setup.sh --dry-run`.

Present a short consolidated plan (model choices + bullet list of writes/create/backups
sourced from the sub-tools' dry-run output).

### 7.4 Confirm
- If `--dry-run`: exit `0`.
- If `--yes-apply`: proceed.
- Else prompt: `Apply these changes? [Y/n]` (default yes). `n` → exit `2`.

### 7.5 Apply (order matters)
1. Copy temp candidate file → `"$PROJECT_ROOT/candidate_models.json"`. If copy fails
   (e.g., disk full, permission denied) → exit `1` immediately.
2. Guard **without** `--dry-run`. If guard exits non-zero → exit `1` (but guard's side
   effects like `.scratch/` and gitignore changes are already written; backups exist).
3. Model install **without** `--dry-run`. If model installer exits non-zero → exit `1`
   (backups exist for config changes).
4. If `--global-commands`: `global-handoff-setup.sh` (no `--dry-run`). If it exits
   non-zero → exit `1` (backups exist).

(All apply steps are always ordered guard → model → optional global-commands; no partial
recovery or selective skipping.)

### 7.6 Post-setup validation
If `opencode` is available: run `opencode debug config --pure` in `PROJECT_ROOT`.
- success → note `Config validated: OK`.
- failure → print error, exit `4`.
If unavailable → print `Config validation skipped (opencode CLI not found).` and continue.

### 7.7 Success summary (≤ ~10 lines)
```
✓ Vibe setup complete: <project basename>
  Models (local): complex=<slug> · routine=<slug> · explore=<slug>
  Guardrails: .scratch/ · opencode.jsonc · docs/agent-policy.md
  Commands (local): /handoff /resume /guard
  Config validated: OK
Next:
  cd <project> && opencode      # press Tab to choose complex or routine
  Guide: <toolkit>/opencode_toolkit_getting_started_guide.md §4
```
Backups are still created by the sub-tools but are not enumerated here (keeps it short).
Include the "Commands installed" line only when it fits within the ~10-line budget; if
`--global-*` is used, swap `(local)` for `(global)`.

---

## 8. Model Selection Algorithm

### 8.1 Capability tiers (new constant in `recommend-models.py`)
A `MODEL_TIERS` map partitions `CANDIDATE_MODELS` into two groups:

- `frontier` (candidate for `complex`): `anthropic/claude-sonnet-4.6`,
  `anthropic/claude-opus-4.6`, `openai/gpt-5.4`, `google/gemini-3.1-pro-preview`,
  `qwen/qwen3.5-397b-a17b`, `deepseek/deepseek-v3.2`.
- `cheap` (candidate for `routine`/`explore`): `deepseek/deepseek-v4.1-flash-1017`,
  `z-ai/glm-5.3-flash`, `openai/gpt-oss-120b`, `anthropic/claude-haiku-4.5`,
  `openai/gpt-5.4-mini`, `google/gemini-3-flash-preview`, `qwen/qwen3-coder`,
  `qwen/qwen3-coder-next`.

### 8.2 Metric
- Session mode (≥1 root session): metric = simulated USD from `calc_bucket_cost` for the
  observed workload (existing behavior).
- Catalog-only mode (no sessions): metric = blended price per 1M tokens,
  `0.25 * input + 0.75 * output` (output-weighted for agent workloads).

### 8.3 Assignment (deterministic)
Within the filtered catalog (ZDR-filtered unless `--no-zdr-ok`):
- `complex` ← **lowest simulated-cost** (session) **or lowest blended-price** (catalog-only)
  model in the `frontier` tier that is present. Cost is the primary driver; this scales as
  LLM pricing evolves.
- `routine` ← lowest-metric model in the `cheap` tier that is present.
- `explore` ← lowest-metric model in the `cheap` tier. (If a strictly cheaper `cheap`
  model exists than the selected `routine`, use that instead; otherwise, `explore` = `routine`.)
If a tier has no available model, fall back to that tier's hardcoded representative
(§8.4).

### 8.4 Hardcoded fallback subset (final resort)
```
complex = anthropic/claude-sonnet-4.6
routine = deepseek/deepseek-v4.1-flash-1017
explore = deepseek/deepseek-v4.1-flash-1017
```
These mirror the installer template defaults. Used only when the live catalog cannot be
fetched. The umbrella writes them to `candidate_models.json` and prints:
`⚠ Could not reach the OpenRouter catalog; using built-in model defaults. Re-run
./recommend-models.py when online to audit costs.`

### 8.5 Top-3 summary output
```
Recommendation (top 3 by simulated cost):        # or "by blended price"
  1. <slug>   ~$X.XX
  2. <slug>   ~$X.XX
  3. <slug>   ~$X.XX
Selected:
  complex → <slug>  (~$X.XX)
  routine → <slug>  (~$X.XX)
  explore → <slug>  (~$X.XX)
```
No full ranked table in this mode.

---

## 9. Changes to `recommend-models.py`

### Model Evaluation Scope (v1.0.5+)

By default, `recommend-models.py` now evaluates **all models in the ZDR-compliant OpenRouter catalog** rather than a pre-filtered subset. This enables:
- **Discovery of new models** as they're added to OpenRouter
- **Full-catalog pricing updates** on each refresh (Week 2+ recommendations capture pricing changes)
- **Better mode divergence** (the five `--optimize-for` modes can pick from different regimes)

**Backward compatibility:** Pass `--models <list>` to restrict evaluation to specific model IDs (useful for offline analysis or testing).

**Workflow implications:**
- **Week 1 (Bootstrap, no sessions):** `recommend-models.py --auto-select --save` ranks all catalog models by blended price
- **Week 2+ (Refresh, with sessions):** `recommend-models.py --auto-select --refresh-catalog --save` ranks all catalog models by workload-simulated cost, discovering new models and pricing changes

### New flags (all additive; defaults unchanged):
- `--catalog-only`: skip the DB entirely; rank candidates by blended catalog price.
- `--auto-select`: enable automatic assignment and no-session fallback:
  - **Internal fallback logic** (all in one pass):
    1. Fetch pricing (catalog) from OpenRouter (or use cache with `--offline`).
    2. Try session-based path: connect to OpenCode DB, check for ≥1 root session.
       - If sessions found: rank candidates by simulated cost (session mode).
       - If no sessions found: **internally switch** to catalog-only ranking (by blended
         price) **using the already-fetched pricing** (no second fetch).
    3. If pricing fetch fails at step 1 (network down, catalog unreachable) → exit `3`.
    4. Auto-assign tiers per §8.3: select complex (lowest-cost frontier), routine
       (lowest-cost cheap), explore (same as routine).
    5. With `--save PATH`, write `{"complex":"<slug>", "routine":"<slug>",
       "explore":"<slug>"}`.
    6. Print top-3 summary + assignments to stdout.
  - `--auto-select` is incompatible with explicit `--complex-model`/`--routine-model`
    ranks (error, exit `1`).
- `--top N` (default `3`): limit the summary table to N rows.

Behavior:
- Existing session/audit/`--save`-with-ranks behavior is unchanged when these flags are
  absent.
- Exit codes: `0` ok, `1` usage/data error (including `--auto-select` + `--complex-model`),
  `3` catalog/network unavailable under `--auto-select`/`--catalog-only`.

---

## 9.1 Five-Mode Optimization Framework (v1.0.4+)

### Overview

The `--optimize-for` flag selects a model-selection strategy across three roles (complex, routine, explore) using hard-coded cost regimes:

- **Regime 1 (Budget):** < $1/M (cheapest models for deterministic work)
- **Regime 2 (Sweet Spot):** $0.3–$3/M (frontier + budget mix; best cost-per-capability)
- **Regime 3 (Premium):** > $3/M (best reasoning, guaranteed reliability)

### Modes

| Mode | Complex | Routine | Explore | Use Case |
|------|---------|---------|---------|----------|
| `cheapest` | Regime 1 | Regime 1 | Regime 1 | Cost minimization; MVP |
| `balanced` | Regime 2 (median) | Regime 2 (median) | Regime 1 (cheapest) | **Recommended default**; most teams |
| `optimal` | Regime 3 (cheapest) | Regime 2 (median) | Regime 1 (cheapest) | Quality-critical code; R&D |
| `open-weighted` | Regime 2 open-source (cascade ↓) | Regime 2 open-source (cascade ↓) | Regime 1 open-source | Privacy/licensing; open-source mandate |
| `maxxed` | Regime 3 | Regime 3 | Regime 3 | Mission-critical; cost-agnostic |

### Implementation Details

**Core Components:**
- `Regime` enum: BUDGET, SWEET_SPOT, PREMIUM
- `ModelRole` enum: COMPLEX, ROUTINE, EXPLORE
- `RegimeClassifier`: assigns models to regimes, finds per-regime median/cheapest
- `Recommendation` dataclass: role, model_id, regime, cost_per_million, fallback flags
- `MODE_CONFIG` dict: mode → {role → target regime}
- `recommend()` function: selects models per mode
- `SubAgentAdaptor` class: adapts explore based on sub-agent ratio > 0.5

**Sub-Agent Adaptation:**
- Queries `~/.local/share/opencode/opencode.db` for session history (last 20 root sessions)
- Calculates `sub_agent_ratio = sub_agent_turns / (root_turns + sub_agent_turns)`
- If ratio > 0.5, overrides explore to Regime 1 cheapest to reduce cost amplification
- Graceful fallback if DB unavailable

**Open-Weighted Fallback Cascade:**
- Open-source status comes from catalog metadata: OpenRouter's
  `is_open_weight` flag, then `hugging_face_id`, then the legacy
  `OPEN_SOURCE_MODELS` slug allowlist (for schema-2 caches, offline caches, and
  direct-provider models).
- Prioritizes open-source models in target regime
- If none found, cascades: Regime 3 → Regime 2 → Regime 1
- Last resort: closed-source from target regime

---

## 9.2 Selection Output, Save Semantics & Unpriced Handling (v1.0.5+, IMPLEMENTED)

> Status: **implemented** (`recommend-models.py`, `setup-vibe.sh`). Design rationale:
> `recommendation-design.md` (§"Phase 2"). Test plan: `output-selection-testplan.md`.
> `--save`/`--auto-select` remain as hidden deprecated aliases.

### 9.2.1 Two selection philosophies (must be clearly distinguished in output)

`recommend-models.py` presents two independent selection mechanisms. The output MUST label
them so users can tell them apart:

- **Cost ranking (workload-aware, cache-aware).** Every catalog model is scored with
  `calc_bucket_cost()` using the *observed token mix* from recent sessions (fresh-in,
  cache-read, cache-write, out+reason). Ordering therefore reflects the user's real spend
  (cache-heavy profiles weight cache-read price heavily). Candidate set = full ZDR catalog
  (or `--models` subset if given); it is **not** "models the user has used."
- **Engine recommendations (regime-based, cache-blind, workload-independent).** Derived from
  `selection_from_results()` → `recommend()` using
  `blended_price = 0.25·in + 0.75·out`, bucketed into budget/sweet-spot/premium
  (`MODE_CONFIG`, §9.1). This ignores cache and the user's token mix (only the sub-agent
  ratio > 0.5 nudge applies).

### 9.2.2 Output layout (all three sections always printed)

A one-line prelude states the distinction. Then:

**[1] Cost ranking table** — worth showing even when nothing is saved.
- With session data:
  `[1] COST RANKING — live catalog × YOUR workload (cache-aware)` — "All catalog models
  (not only ones you've used), scored with the token mix from the last {N} root sessions.
  Sorted by '{mode}'. Showing top {K} of {M} evaluated."
- Without session data (DB missing/empty): switch the basis to blended price (workload zeros
  are meaningless):
  `[1] COST RANKING — live catalog, blended price (NO session data)` — note that
  workload-weighted ranking needs sessions and that `[3]` is the recommended default.
- **Unpriced models are listed separately, NOT ranked** (see §9.2.5).

**[2] Rank choices (complex / routine / explore)** — table positions:
`[2] RANK CHOICES — models at chosen positions in the cost ranking above`, showing
`complex (rank m)`, `routine (rank n)`, `explore (cheapest, rank o)`, the source
(explicit flags / `--rank-select` defaults / none), and save status.

**[3] Engine recommendations (complex / routine / explore)** — always shown:
`[3] ENGINE RECOMMENDATIONS — regime-based, current catalog blended price
(workload-independent, cache-blind)`, listing each role → model `[regime] ~$x/M`, the basis
(`0.25·in + 0.75·out` → budget/sweet-spot/premium), and save status. When no session data,
append `— recommended default (no workload)`.

### 9.2.3 Save semantics (replaces `--save`)

- **Saving is triggered by a selection mode; `--save` is no longer required.**
- New flag **`--output PATH`**: target file. **Default: `./candidate_models.json`
  (current working directory).**
- **`--save`** → hidden, deprecated alias for `--output` (still accepted; prints a
  deprecation warning; omitted from `--help`). Removal deferred to a future version.
- **`--auto-select`** → hidden, deprecated alias for `--engine-select` (still accepted;
  prints a deprecation warning; omitted from `--help`). Removal deferred.
- Preview without writing = pass **neither** selection mode; both `[2]` and `[3]` still print,
  save status shows "NOT saved".

Save-trigger matrix:

| Invocation | Saves to `--output` |
|---|---|
| neither selection mode | nothing; print "Nothing saved" |
| any rank flag (`--complex-model`/`--routine-model`/`--explore-model`) | rank picks (see defaults) |
| `--rank-select` | rank picks with pure defaults |
| `--engine-select` (or hidden `--auto-select`) | engine complex/routine/explore |
| `--engine-select` + any rank flag / `--rank-select` | **error** |
| `--output` with no selection mode | warn "nothing selected to save" |

### 9.2.4 Rank selection & role-aware defaults

- **Trigger:** `--rank-select` OR any explicit rank flag saves rank picks (they compose;
  `--rank-select` alone persists the defaults).
- **Defaults** (used for any role not explicitly given; computed over the **full evaluated
  result set**, not just the displayed top-K):
  - `complex` → rank **#1**
  - `routine` → rank **#2**
  - `explore` → **cheapest *priced* model** (see §9.2.5); reported as "cheapest, rank {o}"
- Explicit values override the corresponding default; unspecified roles keep the default.
- `explore` is **always written** to the saved file (drives `small_model` and
  `agent.explore.model` in `setup-global-model-choices.sh`, which already falls back to
  `routine` when absent). Because defaults use cheapest-*priced*, `explore` is always a sane,
  priced model.

### 9.2.5 Unpriced vs genuinely-free models (the `priced` flag)

OpenRouter's `pricing.prompt`/`pricing.completion` are absent for models with no pricing
metadata and present (possibly `"0"`) for real prices, including genuinely free models.
Today both collapse to `in=0, out=0` and are indistinguishable.

**Required change:** during catalog fetch, record a per-model **`priced`** boolean —
`True` iff both `prompt` and `completion` keys are present and non-null in the raw pricing
object. Carry it in the rates dict (`calc_bucket_cost`/`blended_price` ignore the extra key).

Behaviour:
- **Genuinely free** (`priced=True`, in/out = 0): eligible like any priced model; shows as
  `$0.00 [free]`.
- **Unpriced** (`priced=False`): shown in a separate **"[1] Unpriced (not ranked — unknown
  cost)"** list (not in the ranking); **excluded from all defaulted picks**; if a user
  **explicitly** selects one, **warn and omit that key** from the saved file (installer
  falls back). Never auto-selected.
- Keep the existing "no pricing metadata" warnings (not treated as spam); refine wording to
  distinguish `[free]` vs `[unpriced]`.
- **Validation required before relying on this:** confirm the `prompt`/`completion` presence
  semantics against the **live OpenRouter `/api/v1/models` payload and the OpenCode v2 model
  schema** in use. If the schema cannot reliably distinguish free from unpriced, fall back to
  treating all `in=0,out=0` as unpriced (exclude from defaults) and document the limitation.

### 9.2.6 No-session behaviour

- `[1]` uses the blended-price basis (labeled "NO session data").
- `[3]` is marked "recommended default (no workload)".
- `--engine-select` works and is the first-run path; **`setup-vibe.sh` MUST be updated to
  call `--engine-select --output <path>`** instead of `--auto-select --save <path>`.
- `--rank-select` is still allowed; it saves blended-price rank picks **with a note** that no
  workload data was available.

### 9.2.7 `--help`

Add an examples epilog covering `--engine-select` and `--rank-select` (with `--output`).
Hide `--save` and `--auto-select` (still accepted, deprecation warnings).

### 9.2.8 Acceptance criteria

- All three sections print with the labels above, whether or not anything is saved.
- Save-trigger matrix implemented exactly; conflicting select modes error with a clear message.
- `priced` flag distinguishes free vs unpriced; unpriced never defaulted; explicit unpriced
  warns + omits; unpriced shown in the separate not-ranked list; warnings retained.
- No-session run switches `[1]` to blended price, marks `[3]` recommended, saves engine picks
  under `--engine-select`; `setup-vibe.sh` updated.
- `--save`/`--auto-select` hidden but functional with deprecation warnings.
- **Line coverage of `recommend-models.py` stays ≥ 90%** (see test plan; measured with the
  stdlib `sys.settrace` harness at `.scratch/tmp/cov_harness.py`).

---

## 11. Changes to `setup-global-model-choices.sh`

Add:
- `--config <path>`: override the target file.
  - When set: `TARGET_FILE=<path>`, `CONFIG_DIR=$(dirname <path>)`,
    `BACKUP_DIR="$CONFIG_DIR/backups"`.
  - Existing-source detection checks `TARGET_FILE` first, then a sibling
    `<dir>/opencode.json`.
  - `CONFIG_DIR` is created automatically (`mkdir -p`) if absent.
  - Dry-run diff, backups, and validation behave exactly as today, but relative to the
    new target.
- When `--config` is absent: behavior is **identical** to today (global
  `~/.config/opencode/opencode.jsonc`).

Note: the script name still says "global"; `--config` is the project-local escape hatch.
Document this in `--help`.

---

## 12. Interaction with `guard-project.py` / `global-handoff-setup.sh`

- Guardrails are **always project-scoped** (`.scratch/`, project `opencode.jsonc`,
  `docs/agent-policy.md`). Command *scope* (`--local-commands` vs `--global-commands`)
  is independent of guardrail scope.
- Apply order: **guard first, model install second**, because both deep-merge into the
  same project `opencode.jsonc`. Guard is the sole permission/policy owner and
  contributes `$schema`, `permission(s)`, and `instructions`. The model template is
  model-only by default: it contributes `model`, `small_model`, and the `complex` /
  `routine` / `explore` agent profiles without permissions, compaction, or `build`.
  `--with-profile-defaults` explicitly adds `compaction` and disables the `build`
  agent; `setup-vibe.sh` requests it to preserve the one-command defaults.
- Global configs are model-only by default and carry no permission baseline; use
  project-scoped `guard-project.py` for guardrails. Existing permission/compaction
  blocks in an existing config are preserved by merges and overwrites.
- `--overwrite` overwrites model-owned keys only and preserves unrelated config keys
  (`permission`/`permissions`, `compaction`, custom keys, other agents).
- `--global-commands` runs `global-handoff-setup.sh` (which writes
  `~/.config/opencode/commands/`); `--local-commands` uses
  `guard-project.py --install-commands` (writes `<project>/.opencode/commands/`).

### Scope matrix
| models \ commands | local (default)                              | global                                  |
| ----------------- | -------------------------------------------- | --------------------------------------- |
| local (default)   | project `opencode.jsonc` + `.opencode/commands/` | project `opencode.jsonc` + `~/.config/opencode/commands/` |
| global            | global `opencode.jsonc` + `.opencode/commands/` | global `opencode.jsonc` + `~/.config/opencode/commands/` |

**Note on config precedence:** OpenCode prefers project-local `./opencode.jsonc` over
global `~/.config/opencode/opencode.jsonc`. With `--global-models`, both configs exist
independently and OpenCode will apply both (project first, then deep-merge global overrides
where specified). To use *only* the global config, the project must have no local
`opencode.jsonc`.

---

## 13. Exit Codes

| Code | Meaning |
| ---- | ------- |
| 0 | Success (or `--dry-run` completed) |
| 1 | Usage error, missing precondition/toolkit file, or unexpected failure |
| 2 | User cancelled at the confirm prompt |
| 3 | Model selection failed and hardcoded fallback could not be written |
| 4 | Post-setup config validation (`opencode debug config --pure`) failed |

---

## 14. Output & Verbosity

- Default: plan + confirm + short success summary. Sub-tool chatter suppressed.
- `--verbose`: stream each sub-tool's stdout/stderr (still summarized at the end).
- Warnings (fallback used, validation skipped) always print, even when quiet.

---

## 15. Error Handling & Fallbacks

- Network/catalog down → hardcoded defaults + warning; continue (exit 0 on success).
- Missing command template / script → exit 1 with the absolute path.
- Guard or installer exits non-zero → abort immediately (propagate), exit 1; no partial
  "success" summary.
- Config validation failure → exit 4 (after changes applied; backups exist).
- Re-running is safe: guard and installer are idempotent and back up changed files.

---

## 16. Security & Access Constraints

- Writes are limited to `PROJECT_ROOT` (always) and, only when explicitly requested via
  `--global-*`, to `~/.config/opencode/` and `~/.config/opencode/commands/`.
- No reads/writes to `~/.ssh`, `~/.aws`, `~/.gnupg`, other repos, `/etc`, `/var`.
- Network is read-only (catalog fetch) and only used for model auditing.
- Respects the repo `docs/agent-policy.md` (`policy_version: 2`).

---

## 17. Testing Plan (offline; `python3 -m pytest -q`)

Extend `tests/test_tooling.py` using the existing patterns (`subprocess.run` for bash,
`monkeypatch` of `urllib.request.urlopen` for network).

`recommend-models.py`:
- `--catalog-only --auto-select --save` with a fake catalog → correct JSON; assert tier
  assignment and blended-price ordering.
- `--auto-select` with a temp SQLite DB containing sessions → session-mode path (reuse the
  existing fake `urlopen` helper) → correct assignment + saved file.
- `--auto-select` with an empty DB → auto-switches to catalog-only internally.
- `--auto-select` when `urlopen` raises → exit `3` (internally recovers or fails).
- `--top 3` summary prints exactly 3 ranked rows + 3 assignment lines; no full table.
- `--auto-select` + `--complex-model` → exit `1`.

`setup-global-model-choices.sh`:
- `--config <project>/opencode.jsonc` creates/merges the project config, backs up
  alongside it, and `--dry-run` writes nothing.
- Merge onto a config previously written by `guard-project.py` preserves `permission`.
- Parent directories are created (`mkdir -p`).

`setup-vibe.sh` (bash integration; deterministic/offline):
- Test hook: script honors `VIBE_RECOMMEND_CMD` env variable (default
  `"$TOOLKIT_DIR/recommend-models.py"`) so tests can point at a stub that writes a fixed
  candidate file, avoiding network. Implementation: `RECOMMEND_CMD="${VIBE_RECOMMEND_CMD:-$TOOLKIT_DIR/recommend-models.py}"` and use `$RECOMMEND_CMD` for invocation.
- `--dry-run` → exit 0, no files created, shows the plan.
- `--yes-apply` (local defaults, stubbed recommend, CLI absent) → creates
  `opencode.jsonc`, `.scratch/`, `.opencode/commands/`, `candidate_models.json`;
  prints "validation skipped"; exit 0.
- Stub recommend exits `3` → hardcoded candidate file written + warning; exit 0.
- Unknown flag → exit 1.

Also required to pass: `bash -n ./*.sh`, `python3 -m py_compile ./*.py`, optional
`shellcheck ./*.sh`.

---

## 18. Documentation Updates

- `opencode_toolkit_getting_started_guide.md` §4 Scenario A: lead with
  `./setup-greenfield.sh` as the one-command path; keep the manual steps as the
  "what it runs under the hood" reference.
- Repository Layout table: add `setup-greenfield.sh` (Setup / Umbrella) row describing
  the interactive, local-by-default behavior and flags.
- Mention `setup-global-model-choices.sh --config <path>` and
  `recommend-models.py --catalog-only/--auto-select` in the relevant tool descriptions.

---

## 19. Backward Compatibility

- All new CLI flags are additive; existing invocations and defaults are unchanged.
- `setup-global-model-choices.sh` remains global-first when `--config` is omitted. It will be
  deprecated in favor of `setup-model-choices.sh` (§24.1), kept as a compatibility wrapper
  until a future release removes it.
- `recommend-models.py` session/audit/`--save`-with-rank behavior is unchanged when new
  flags are absent.
- No changes to file formats except the already-supported `candidate_models.json` shape
  (`complex`, `routine`, optional `explore`).

---

## 20. Deferred / Out of Scope

- `--team-template` mode (shared template repo / team defaults).
- A dedicated team umbrella script.
- `/vibe` slash command.
- Multi-machine model/config sync.

---

## 21. Acceptance Criteria

- [ ] First-time user can run `./setup-vibe.sh`, accept the plan, and reach a ready
      `opencode` state with **local** models and **local** commands, with no flags.
- [ ] No prior sessions + reachable catalog → catalog-only top-3 summary + saved file.
- [ ] No prior sessions + unreachable catalog → hardcoded defaults + clear warning.
- [ ] With sessions → session-based top-3 summary + saved file.
- [ ] `--dry-run` writes nothing and exits 0.
- [ ] `--yes-apply` skips the prompt.
- [ ] `--global-models` / `--global-commands` switch scope; defaults stay local.
- [ ] Post-setup `opencode debug config --pure` success reported; failure → exit 4.
- [ ] Exit codes match §12.
- [ ] `python3 -m pytest -q` passes (existing 69 + new tests); `bash -n`, `py_compile`
      clean.
- [ ] `git status -s` shows only intended source/doc changes.

---

## 22. Open Questions — RESOLVED

**Q1. Blended-price weights and tier membership**
✓ Resolved: Accept as specified in §8.1 — `0.25·input + 0.75·output` and the stated tier split.

**Q2. `complex` in session mode: lowest-cost frontier vs. fixed preferred frontier?**
✓ Resolved: **Lowest simulated cost within frontier tier** (option A). Cost is the primary
driver and will become more important as LLM pricing evolves. Deterministic and
consistent with catalog-only mode.

**Q3. Keep `GREENFIELD_RECOMMEND_CMD` test hook or refactor to Python helper?**
✓ Resolved: **Keep the env override hook** (option A, renamed `VIBE_RECOMMEND_CMD`).
Minimal, allows offline tests to stub network, keeps `setup-vibe.sh` thin.

---

## 23. Distribution & Release

### Distribution channels
- **Snap** (`snap install vibe-toolkit`) — primary; strict confinement.
- **tar.gz** from GitHub Releases — for users who do not want or cannot use snap.

### Distribution-specific documentation
- Root `README.md` — distribution-agnostic choice page (snap vs tar.gz).
- `INSTALL_SNAP.md` — snap-only instructions (repo only; NOT shipped in tar.gz).
- `INSTALL_TARBALL.md` — tar.gz instructions (repo AND `docs/` inside tar.gz).
- `opencode_toolkit_getting_started_guide.md` — shared by both channels; unchanged.

### tar.gz layout (`vibe-toolkit-<version>/`)
```
README.md
docs/
  INSTALL_TARBALL.md
  opencode_toolkit_getting_started_guide.md
  guard-project.md
  handoff.md resume.md handoff-auto.md resume-auto.md   (reference copies)
tools/
  <all commands .sh/.py, including opencode_config.py and opencode_sessions.py>
  handoff.md resume.md handoff-auto.md resume-auto.md    (working templates)
  candidate_models.example.json
```
- **Excluded** from tar.gz: `tests/`, `.scratch/`, `.git/`, `.github/`,
  `snapcraft.yaml`, `SPEC.md`, `INSTALL_SNAP.md`, `enhancement.md`, `fixplan.md`.
- All executables and working templates live in `tools/` so the existing
  `SCRIPT_DIR`/`TOOLKIT_DIR` resolution works with **no code changes**. Tools and
  templates must remain co-located; they are not individually relocatable.

### Versioning
- The git tag (`vX.Y.Z`) is the **single source of truth** for the version. CI
  derives the version from the pushed tag; no version is duplicated in source.

### Release automation (GitHub Actions — `.github/workflows/release.yml`)
- Trigger: push of a tag matching `v*`.
- Steps: checkout → run `python3 -m pytest -q` → derive version from tag →
  stage `vibe-toolkit-<version>/{docs,tools}` → `tar czf` → SHA256 → create a
  GitHub release with auto-generated notes and copy-paste install/PATH commands.
- Snap publishing remains **manual** (`snapcraft push`) until store approval;
  automation will be added afterward.

### Extraction & PATH (documented in release notes and `INSTALL_TARBALL.md`)
```bash
mkdir -p ~/.local/opt/vibe-toolkit
tar xzf vibe-toolkit-<version>.tar.gz -C ~/.local/opt/vibe-toolkit --strip-components=1
echo 'export PATH="$PATH:$HOME/.local/opt/vibe-toolkit/tools"' >> ~/.bashrc
source ~/.bashrc
setup-vibe.sh --help
```
- `--strip-components=1` keeps a **stable** `~/.local/opt/vibe-toolkit/tools`
  path across upgrades.
- Prerequisites and deep troubleshooting remain centralized in
  `opencode_toolkit_getting_started_guide.md`; install guides stay minimal.

---

## 24. Planned Follow-Up Features (tracked issues)

> Status: **planned**; tracked as issues #22, #23, #24 and draft PRs #19, #20, #21.
> Implementation order: #22 (local model setup) → #23 (show model setup) → #24 (guard hardening).

### 24.1 Local project model setup (#22 / PR #19)
- Add `--local`/`--global` to `setup-global-model-choices.sh`; `--local` targets
  `<project-root>/opencode.jsonc` (default: git top-level or cwd).
- New `setup-model-choices.sh` wrapper (default `--local`) forwarding the existing flags.
- Deprecate `setup-global-model-choices.sh`: help banner plus a stderr warning when invoked
  directly, suppressed when called by the wrapper. Remove in a future release.
- `setup-vibe.sh` uses the wrapper; add a snap app.
- Acceptance: local/global targets work; the wrapper emits no deprecation warning; direct use warns.

### 24.2 Model visibility (#23 / PR #20)
- New `show-model-setup.py`: `--global`, `--local`, `--effective` (default all), `--state`,
  `--json`, `--project-root`.
- Shows `model`, `small_model`, and `agent.*.model` with source and effective values.
- Default prints a TUI-state hint without reading the state file; `--state` reads
  `${XDG_STATE_HOME:-~/.local/state}/opencode/model.json`.
- Honor `XDG_CONFIG_HOME`, `XDG_STATE_HOME`, `SNAP_REAL_HOME`.
- Acceptance: read-only, no network, XDG-aware, graceful missing/malformed state.

### 24.3 Guardrail hardening (#24 / PR #21)
- Merge project-only `instructions: ["docs/agent-policy.md"]`.
- V1 keeps `external_directory: ask`; V2 emits `deny` with allows for the toolkit dir and
  `$HOME/.local/share/opencode/opencode.db*`.
- Broader sudo patterns; per-agent bash (`explore` deny); semantic post-write verification.
- Align installer templates; replace `/tmp` with `.scratch/tmp` in templates/docs.
- Acceptance: policy loaded, active schema verified, stronger existing values not weakened.
