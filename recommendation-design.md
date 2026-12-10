# Model Recommendation Design: Workload-Aware Catalog Ranking

**Version:** 1.0  
**Date:** 2026-12-10  
**Author:** Design discussion with Samir Kamerkar  
**Status:** Approved for implementation

---

## Problem Statement

### Current Limitation
The `recommend-models.py` tool currently exhibits a **design paradox**:

1. **Week 1 (Initial Setup, No Sessions):**
   - Catalog-only mode ranks all CANDIDATE_MODELS by blended price
   - Works fine ✓

2. **Week 2+ (Refresh with Sessions):**
   - Extracts workload pattern from sessions (useful data) ✓
   - **But:** restricts evaluation to models from prior recommendations
   - Five optimization modes re-rank the same subset → **modes converge**
   - Cannot discover new models added to OpenRouter
   - Cannot take advantage of pricing changes
   - Misses opportunity to recommend better models for the same workload ✗

### Why This Happens
- `extract_workload()` builds token buckets from sessions (line 359–397)
- But main loop (line 1277) only evaluates `args.models` (defaults to CANDIDATE_MODELS)
- **Sessions are used only as a weighting factor**, not to expand the evaluation set
- Result: All five modes pick from the same pre-filtered pool → they diverge only on price, not on workload-aware strategy

### User Impact
When a user returns to get updated recommendations (a natural workflow):
- They expect new pricing to be reflected
- They expect access to newly-released models
- They expect different project workloads to shift recommendations
- **Currently:** Only CANDIDATE_MODELS are re-ranked; discovery stops

---

## Design Goals

1. **Enable full-catalog discovery** when sessions are available
2. **Decouple workload extraction from model selection scope**
3. **Preserve backward compatibility** (--models flag for fine-grained control)
4. **Minimize cost** (cataloging is O(1); only network fetch dominates)
5. **Provide transparency** (short messages on why recommendations changed)

---

## Solution Architecture

### Core Insight
The five modes can truly diverge **only with real workload data**. Your workflow provides this:
- Week 1: No workload → catalog-only ranking (best available)
- Week 2+: Workload exists → rank *full catalog* with workload metrics → modes diverge meaningfully

### Key Design Changes

#### 1. Decouple Evaluation Scope from CANDIDATE_MODELS

**Current behavior (line 1277–1298):**
```python
for mid in args.models:  # defaults to CANDIDATE_MODELS (15 models)
    if mid not in pricing:
        skip()
    calculate_cost(mid)
```

**New behavior:**
```python
# If --models specified: use that (backward compat)
# Else: evaluate ALL models in pricing (full catalog)
models_to_eval = args.models if args.models else list(pricing.keys())

for mid in models_to_eval:
    if mid not in pricing:
        skip()
    calculate_cost(mid)  # Same logic, but applied to full catalog
```

**Effect:**
- Week 1 (no sessions, catalog-only): ranks all ZDR-compliant models by blended price
- Week 2+ (with sessions): ranks all ZDR-compliant models by workload-simulated cost
- Both paths use the same regime classifier and five-mode selection logic
- Full catalog (~300 models) evaluated at same computational cost as 15 models (~5ms vs ~1ms)

#### 2. Preserve Backward Compatibility
- `--models <list>` flag: restricts to specified models (unchanged)
- Use case: offline analysis, testing, fine-grained control
- Cost of keeping: minimal (single parameter check)

#### 3. Add Transparent Comparison Output
- When recommendation changes (Week 2 vs Week 1):
  - Show pricing delta: `routine: $0.17/M → $0.14/M`
  - Show availability: `NEW: z-ai/glm-5.3-flash (not in prior set)`
  - Show workload shift: `sub-agent ratio 60% → 20%`
- Compare against saved `candidate_models.json` if present
- Format: short phrases, no analysis walls

#### 4. Workload Profile Remains Ephemeral (Phase 1)
- Recomputed fresh each run from `--recent N` sessions
- If sessions change significantly → recommendations shift automatically
- No new persistence layer or profile files (see Future Work)
- `--recent` parameter gives user control over window

---

## Implementation Plan

### Stage 1: Enable Full-Catalog Ranking (Core Fix)

**Changes to `recommend-models.py`:**

1. **Line 1277–1298 (main evaluation loop):**
   - Replace hardcoded `for mid in args.models:`
   - With: `models_to_eval = args.models if args.models else list(pricing.keys())`
   - Rest of loop unchanged

2. **Line 1200–1208 (error message):**
   - Update if no results: explain that full catalog was searched (when --models not specified)

3. **CLI behavior** (unchanged):
   - `--refresh-catalog`: forces fresh fetch (already exists)
   - `--auto-select`: auto-detects sessions, falls back to catalog-only
   - `--models`: override scope (backward compat)

**Code signature (pseudocode):**
```python
def main() -> int:
    # ... existing arg parsing ...
    
    pricing = resolve_catalog_pricing(...)
    
    # NEW: determine evaluation scope
    if args.models:
        models_to_eval = args.models  # explicit override
    else:
        models_to_eval = list(pricing.keys())  # full ZDR-compliant catalog
    
    # ... existing session extraction ...
    
    results = []
    for mid in models_to_eval:  # CHANGED: use full catalog by default
        if mid not in pricing:
            # skip with warning (same as before)
            continue
        
        # ... existing cost calculation logic ...
        # Uses calc_bucket_cost() if sessions, blended_price() if not
        results.append((total, root, sub, mid, rates))
    
    # ... rest unchanged (sorting, modes, output) ...
```

### Stage 2: Add Comparison Output (Nice-to-Have, Phase 2)

**New optional output:**
```
Updated recommendation (pricing changed since 2026-12-07):
  complex:   anthropic/claude-haiku-4.5          [SAME]
  routine:   deepseek/deepseek-v4.1-flash-1017  [SAME]
  explore:   z-ai/glm-5.3-flash                 [$0.17 → $0.14/M]

Models discovered:
  - openai/gpt-5.5-preview (new on catalog)
```

**Implementation:**
- Load prior `candidate_models.json` if exists
- Compare model IDs and prices
- Print deltas (optional flag: `--show-changes`)

### Stage 3: Integration Tests (Phase 1)

**New test scenarios in `tests/test_tooling.py`:**

1. **First run (no sessions):**
   ```python
   def test_auto_select_no_sessions_evaluates_full_catalog():
       # Create empty DB (no sessions)
       # Mock catalog with 50 models
       # Run: recommend-models.py --auto-select --save
       # Verify: results include models beyond CANDIDATE_MODELS
   ```

2. **Second run (same project, new catalog prices):**
   ```python
   def test_auto_select_refresh_discovers_price_changes():
       # Week 1: Save recommendations with Catalog A
       # Week 2: Mock new Catalog B (different prices)
       # Run: recommend-models.py --auto-select --refresh-catalog
       # Verify: recommendations differ (or same if thresholds unchanged)
   ```

3. **Different workload (changed project):**
   ```python
   def test_auto_select_workload_shift_changes_recommendations():
       # Build session DB with sub_agent_ratio = 0.6
       # Run: recommend-models.py --auto-select
       # Verify: explore model selected for high sub-agent cost
       # Modify DB to ratio = 0.1
       # Run: recommend-models.py --auto-select
       # Verify: explore model changed (cheaper)
   ```

4. **Full catalog evaluation:**
   ```python
   def test_auto_select_evaluates_all_catalog_models_by_default():
       # Mock catalog with 300 models
       # Run: recommend-models.py --auto-select
       # Verify: results.length() >= 150 (not capped at CANDIDATE_MODELS)
   ```

5. **Backward compat (--models flag):**
   ```python
   def test_auto_select_respects_models_override():
       # Mock catalog with 300 models
       # Run: recommend-models.py --auto-select --models a/m1 a/m2 a/m3
       # Verify: results.length() == 3 (only specified models evaluated)
   ```

---

## Constraints & Assumptions

### Constraints
1. **ZDR filtering:** Only ZDR-compliant models evaluated unless `--no-zdr-ok`
2. **OpenRouter catalog:** Requires network fetch (or cached copy with `--offline`)
3. **Workload is session-based:** Cannot recommend without sessions (Week 1 uses catalog-only)
4. **Price stability:** Assumes catalog prices are relatively stable (fetched fresh on each run)

### Assumptions
1. **User workflow:**
   - Week 1: Run `--auto-select --save` to bootstrap (no sessions available)
   - Use OpenCode for a few weeks; sessions accumulate
   - Week 2+: Run `--auto-select --refresh-catalog` to get updated recommendations
   - Expects better models or pricing each time

2. **Catalog size:** ~200–300 models in ZDR set; evaluation cost negligible

3. **Transparency:** Short comparison output is sufficient (users don't need full analysis)

4. **Backward compat:** Existing scripts using `--models` flag continue to work

---

## Scope: What This Changes & What It Doesn't

### Changes
- **Evaluation scope:** From 15 models (CANDIDATE_MODELS) to 300+ models (full catalog) by default
- **Discovery:** New models on OpenRouter automatically included in recommendations
- **Pricing updates:** Price changes captured on each run (with `--refresh-catalog`)
- **Mode divergence:** Five modes can now pick from different regimes more effectively

### Does NOT Change
- CLI interface (flags remain, behavior is backward compatible)
- Session extraction logic (unchanged)
- Regime classifier (unchanged)
- Five-mode selection logic (unchanged)
- Output format (same tables and rankings)
- Database access patterns (read-only, unchanged)
- Exit codes (unchanged)

---

## Future Work (Phase 2+)

1. **Workload profile persistence** (enhancement.md item)
   - Save `~/.scratch/workload-profiles/<timestamp>.json`
   - Track changes over time
   - Option to compare profiles across projects

2. **Comparison output** (Phase 2)
   - `--show-changes` flag to highlight pricing/availability deltas
   - Load prior `candidate_models.json` and report differences

3. **Catalog expansion controls** (Phase 3)
   - `--all-models` flag to disable any filtering
   - `--model-source <file>` to load model list from external file

4. **Model change detection** (Phase 3)
   - Automatic detection: "These models were unavailable last week"
   - Track removed models and suggest migration paths

---

## Success Criteria

### Functional
- [ ] Full catalog evaluated by default (not just CANDIDATE_MODELS)
- [ ] Week 1 (no sessions): catalog-only ranking works
- [ ] Week 2+ (with sessions): workload-aware ranking on full catalog
- [ ] `--models` flag restricts scope (backward compat)
- [ ] All existing tests pass
- [ ] New integration tests pass

### Non-Functional
- [ ] No performance regression (catalog evaluation still ~5ms)
- [ ] Network fetch cost unchanged
- [ ] No new CLI flags required (existing `--refresh-catalog` and `--auto-select` sufficient)

### Documentation
- [ ] Updated SPEC.md with new default behavior
- [ ] Updated `opencode_toolkit_getting_started_guide.md` with workflow examples
- [ ] This design doc preserved in repository

---

## References

- **SPEC.md§9:** Current five-mode framework
- **SPEC.md§9.1:** Regime classifier and optimization modes
- **recommend-models.py:** Main implementation
- **opencode_config.py:** CANDIDATE_MODELS constant
- **enhancement.md:** Future enhancements for profile persistence
- **Handoff context:** `.handoff.md` (session history and prior design decisions)

---

## Approval Sign-Off

**Design:** Approved by Samir Kamerkar (2026-12-10)  
**Implementation:** Ready for Stage 1

---

## Implementation Notes

### Entry Point: main() at line 1023

The key change is minimal and surgical:
- **Before:** `for mid in args.models:` (line 1277)
- **After:** `for mid in (args.models if args.models else list(pricing.keys())):`

Rest of the function flow is unchanged. The five-mode selection, regime classifier, and output formatting all work identically—they just operate on a larger input set.

### Testing Strategy
1. Unit tests: mock catalog with 300 models, verify all evaluated
2. Integration: seed DB with workload, run recommendation flow end-to-end
3. Backward compat: run with `--models a b c`, verify only those evaluated
4. Regression: verify existing test suite still passes

### Rollout Plan
1. Implement Stage 1 (core fix)
2. Run existing test suite (should all pass)
3. Add new integration tests
4. Update SPEC.md and guides
5. Stage 2 (comparison output) in follow-up if needed

---

# Phase 2 — Output Labeling & Selection/Save UX (DESIGN, PLANNED)

> Authoritative behaviour lives in `SPEC.md` §9.2. Test plan: `output-selection-testplan.md`.
> **Not implemented yet.** Discuss prioritization in the next session before coding.

## Problem

Stage 1 made the cost table evaluate the full catalog with the user's workload. But the
output now shows **two different "complex/routine" answers** side by side with no provenance:
the manual rank picks (table rows) and the regime-based `Selected (...)` engine block. Users
cannot tell which is which, or which one `--save` wrote. `--save` also conflates "target
path" and "enable saving," and unpriced `$0` models silently win the budget regime.

## Decisions (and why)

1. **Two clearly separated philosophies.** The **cost ranking** is workload-aware and
   cache-aware (uses `calc_bucket_cost` with the real token mix — for cache-heavy users this
   is the faithful spend model). The **engine** is the fixed `0.25·in + 0.75·out` regime
   heuristic and is workload-independent. They are different tools; label them, don't hide
   either. The cost ranking is the default *for persistence* when the user picks ranks; the
   engine is opt-in via `--engine-select`.

2. **Both blocks always print** (user wants visibility), each with an explicit
   saved/not-saved status line so the earlier confusion cannot recur.

3. **Retire `--save`.** Saving is triggered by a *selection mode* (`--rank-select`,
   `--engine-select`, or any explicit rank flag). Add `--output PATH` (default
   `./candidate_models.json`). `--save`/`--auto-select` become hidden deprecated aliases with
   warnings. This removes the "shown but not saved" trap and the path/trigger overloading.

4. **Role-aware rank defaults** (over the full evaluated set): complex=#1, routine=#2,
   explore=**cheapest priced**. Reason: a blanket explore=rank-3 is catastrophic in
   cost-descending modes (`maxxed`, `optimal`) and a free/unpriced model is a poor `complex`.

5. **Priced flag.** Record `priced` = "pricing keys present" during fetch so genuine free
   (`priced=True, $0`) stays eligible while unknown-cost (`priced=False`) is never defaulted.
   Unpriced models move to a separate "not ranked" list. Explicit unpriced selection warns and
   is omitted from the saved file (sticker-shock protection).

6. **No-session path.** Without sessions the workload ranking is meaningless (all-zero), so
   `[1]` switches to blended price; the engine becomes the recommended default; `setup-vibe.sh`
   uses `--engine-select`. This is the first-run experience.

## Risks / open validations

- **`priced` detection must be validated against the live OpenRouter payload and the OpenCode
  v2 model schema** before relying on it (SPEC §9.2.5). If unreliable, degrade to "all
  zero-priced are unpriced (excluded from defaults)" and document.
- **`explore` is now always written**, which changes `setup-global-model-choices.sh`
  behaviour (it drives `small_model` + `agent.explore.model`). Priced-only defaults keep it
  sane.
- **`balanced`'s table is still cost-ascending** (its "balance" lives only in the engine); a
  footnote should note that rank picks under `balanced` are effectively cheapest.
- Large mechanical churn: `setup-vibe.sh` (2 sites), SPEC, guide, and ~14 test sites reference
  `--save`/`--auto-select`.

## Out of scope (future)

- Making `balanced`'s table actually reflect sweet-spot/mid.
- Unifying the engine to use workload weights.
- Removing the deprecated aliases.
