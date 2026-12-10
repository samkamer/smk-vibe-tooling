# Test Plan — Selection Output, Save Semantics & Unpriced Handling (Phase 2)

Spec: `SPEC.md` §9.2 · Design: `recommendation-design.md` ("Phase 2")
Status: **PLANNED** — do not code until prioritization is agreed (see `.handoff.md`).

## Coverage requirement (recorded)

- **Line coverage of `recommend-models.py` MUST stay ≥ 90%.**
- Baseline before Phase 2: **92.0%** (170 tests passing) after the Stage 1 changes.
- Measurement method (no pip/venv available in this environment; do not install system-wide):
  ```bash
  python3 .scratch/tmp/cov_harness.py    # stdlib sys.settrace harness; prints coverage %
  ```
  The harness runs the pytest suite in-process and reports `recommend-models.py` line
  coverage. Keep it in `.scratch/tmp/`. If a proper `coverage`/`pytest-cov` becomes available,
  reproduce with `pytest --cov=recommend-models --cov-report=term-missing` and confirm parity.
- Gate: a Phase 2 PR is not complete unless the harness reports **≥ 90%**.

All tests use the existing patterns in `tests/test_tooling.py`:
`_load_recommend_models_module()`, `_run_main()` (injects `--models` — fine for many tests),
`_run_main_raw()` (no `--models` — for full-catalog/default tests), `_make_fake_pricing()`,
`_regime_pricing()`, `_rates_for_blended()`, `_create_metrics_db()`,
`_create_empty_sessions_db()`, `_fake_catalog()` + monkeypatched `urllib.request.urlopen`.
No network in tests.

---

## A. Output labeling (all three sections always print)

- **A1 `[1]` workload label present** — run with a session DB; assert stdout contains
  `[1] COST RANKING` and `workload` (cache-aware wording).
- **A2 `[1]` no-session label** — empty DB / missing DB; assert `[1] ... blended price
  (NO session data)` and no workload-weighted claim.
- **A3 `[2]` present with positions** — assert `[2] RANK CHOICES` and `complex (rank`,
  `routine (rank`, `explore (cheapest`.
- **A4 `[3]` present always** — even when nothing is saved, assert `[3] ENGINE
  RECOMMENDATIONS` and three role lines.
- **A5 prelude distinguishes philosophies** — assert the prelude note about cache-aware vs
  cache-blind appears.
- **A6 engine "recommended default (no workload)"** — no sessions ⇒ `[3]` header includes
  that phrase.

## B. Save semantics matrix (no `--save` needed)

- **B1 neither select mode** → nothing written to cwd; stdout says "Nothing saved"; exit 0.
  (Assert no `candidate_models.json` created in a tmp cwd.)
- **B2 any rank flag saves** — `--complex-model 2` (no `--rank-select`, no `--save`) writes
  `--output` (default `./candidate_models.json`) with complex=rank2, routine=default#2,
  explore=default-cheapest-priced. Assert file exists in **cwd**.
- **B3 `--rank-select` saves defaults** — writes complex=#1, routine=#2, explore=cheapest.
- **B4 `--engine-select` saves engine picks** — file contains engine complex/routine/explore.
- **B5 `--output PATH` honored** — save goes to PATH, not default.
- **B6 engine + rank conflict** — `--engine-select --rank-select` and
  `--engine-select --complex-model 1` each exit non-zero with a clear message; no file written.
- **B7 `--output` with no select mode** — warns "nothing selected to save"; no file.
- **B8 default path is cwd** — run from a tmp dir with `monkeypatch.chdir`; assert
  `./candidate_models.json` created there.

## C. Rank selection & role-aware defaults

- **C1 complex default = rank #1** (full evaluated set, not just top-K) — use `--top 2` with
  ≥4 models; assert complex = #1 over full results.
- **C2 routine default = rank #2**.
- **C3 explore default = cheapest *priced*** — include an unpriced cheapest model; assert
  explore is the cheapest **priced** model, not the unpriced one.
- **C4 explicit override per role** — `--rank-select --complex-model 3 --routine-model 4
  --explore-model 1` → exact m/n/o mapping.
- **C5 partial override keeps defaults** — `--routine-model 5` only ⇒ complex=#1, routine=#5,
  explore=cheapest-priced.
- **C6 explore always written** — saved JSON always contains `explore` key (when a priced
  explore exists).
- **C7 ranks over full results** — a rank > displayed top-K still resolvable and saved.

## D. Priced vs unpriced handling

- **D1 `priced` flag set correctly** — feed a fake catalog where one model has
  `pricing.prompt`/`completion` present (`"0"`) and another has no `pricing` keys; assert
  `rates["priced"]` True vs False. (Validates the fetch change; see D7 for live-schema check.)
- **D2 genuinely-free eligible** — priced=True, in/out=0 model can be selected (e.g. as
  cheapest) and is tagged `[free]`, not excluded.
- **D3 unpriced excluded from defaults** — unpriced model at $0 is NOT chosen by any default
  (complex/routine/explore).
- **D4 unpriced in separate not-ranked list** — `[1]` ranking excludes unpriced; a separate
  "Unpriced (not ranked — unknown cost)" list shows them; assert the model id appears there.
- **D5 explicit unpriced selection warns + omits** — `--explore-model <rank-of-unpriced>` ⇒
  stderr warning; saved JSON omits `explore`; other keys still saved.
- **D6 warnings retained** — the per-model "no pricing metadata / unpriced" warning still
  prints during evaluation.
- **D7 LIVE SCHEMA VALIDATION (manual/optional, not in CI)** — with network, fetch
  `https://openrouter.ai/api/v1/models` and confirm the `pricing.prompt`/`pricing.completion`
  presence contract matches D1, and cross-check the OpenCode **v2** model schema in use. If the
  contract does not hold, degrade per SPEC §9.2.5 (treat all zero-priced as unpriced) and add a
  regression test asserting the degraded behaviour.

## E. No-session behaviour

- **E1 empty DB + `--engine-select`** → saves engine picks; `[1]` blended label;
  `[3]` recommended-default phrase.
- **E2 missing DB + `--engine-select`** → same (uses catalog path).
- **E3 `--rank-select` no sessions** → saves blended-price rank picks + a "no workload" note.
- **E4 plain run + no sessions + no select mode** → nothing saved; `[1]` blended; `[3]`
  recommended.

## F. Deprecated flags (hidden but functional)

- **F1 `--auto-select`** behaves like `--engine-select` AND prints a deprecation warning.
- **F2 `--save PATH`** behaves like `--output PATH` AND prints a deprecation warning.
- **F3 hidden from `--help`** — `recommend-models.py --help` does NOT list `--save` or
  `--auto-select`, but DOES list `--engine-select`, `--rank-select`, `--output`.

## G. `--help` examples

- **G1** help epilog contains example lines for `--engine-select` and `--rank-select`
  (with `--output`).

## H. `setup-vibe.sh` integration

- **H1** replace both `--auto-select --save "$CANDIDATE_TEMP"` call sites with
  `--engine-select --output "$CANDIDATE_TEMP"`; dry-run with a fake `recommend-models` exits 0
  and no deprecation warning is emitted.
- **H2** existing `setup-vibe.sh` tests still pass.

## I. Existing test updates (mechanical)

- Update all tests using `--save` → `--output` (and expectations of saved-file triggers to the
  new matrix). ~14 sites currently reference `--save`.
- Update tests using `--auto-select` for saving → `--engine-select`; keep at least one
  `--auto-select` test asserting the deprecation alias still works (F1).
- Update tests that assumed no `explore` key when `--explore-model` absent — now `explore` is
  always written (C6).
- Update `tests` that assert `_handle_auto_select`/label text to new section headers.
- `setup-global-model-choices.sh` tests: confirm explore-key handling unaffected (already
  falls back to routine when absent — remains the safety net for D5).

## J. Regression & coverage gate

- **J1** Full suite green: `PYTHONPATH=. pytest tests/test_tooling.py -q`.
- **J2** Coverage ≥ 90%: `python3 .scratch/tmp/cov_harness.py` (record the number in the PR /
  handoff). Baseline 92.0%.
- **J3** No change to exit codes (§13): 0 ok, 1 usage/data, 3 catalog unavailable under
  engine/catalog-only.

---

## Suggested implementation order (for the next session, after prioritization)

1. `priced` flag in `fetch_openrouter_pricing` + carry in rates; D1/D2/D3 tests.
2. Section labels + always-print layout + separate unpriced list (A1–A6, D4, D6).
3. `--output`, `--rank-select`, `--engine-select`; hide/deprecate `--save`/`--auto-select`
   (B1–B8, F1–F3, G1).
4. Rank defaults (role-aware, priced-only) + explore-always-written (C1–C7).
5. No-session branch (E1–E4) + `setup-vibe.sh` update (H1–H2).
6. Update existing tests (I1–I5); run J1–J3.

Each step must keep the suite green and coverage ≥ 90%.
