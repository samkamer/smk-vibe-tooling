# OpenCode Cost & Context Optimization Toolkit: Team Getting Started Guide

   This toolkit standardizes a **2 Milestones = 1 Session** workflow in OpenCode. It pairs **Tab-switchable model profiles** with **high-density `.handoff.md` checkpoints** and **SQLite telemetry scripts** to limit context growth and constrain sub-agent delegation.

## Prerequisites

- A recent OpenCode CLI installation. Configuration keys, command discovery, and database fields are version-dependent; no minimum OpenCode version is currently guaranteed. Validate your configuration after installation and upgrades.
- Bash, Python 3.10 or newer, and Git for the optional ignore-file setup.
- OpenRouter credentials and model access for the supplied profiles. Live model-catalog audits also require network access; offline tests and database analysis do not.
- `pytest` for the development test suite. ShellCheck is optional.
- An OpenCode SQLite database for real telemetry queries. The scripts default to `~/.local/share/opencode/opencode.db`; use `--db` when your database is elsewhere.

The installers modify user or project configuration. The analytics scripts open databases read-only, and the test suite uses isolated fixtures rather than your real configuration or session database.

## Quickstart

### 0. Initialize or Refresh Project Guardrails

From the target repository, preview and apply the project guard (safe to re-run anytime):

```bash
python3 /path/to/toolkit/guard-project.py --dry-run
python3 /path/to/toolkit/guard-project.py
```

This creates `.scratch/{tmp,cache,toolchains,logs}`, gitignores `/.scratch/`, merges the OpenCode permission policy, and writes `docs/agent-policy.md` plus `docs/engineering-practices.md`. Add `--install-commands` to also install/update the command templates (`handoff`, `handoff-auto`, `resume`, `resume-auto`, `guard-project`, `adopt-best-practices`, `review-design`, `review-code`, `ux-review`).

External-directory access defaults to **ask**: the agent must state the absolute path, read/write intent, reason, scope, and rejected local alternative first. Secrets (`~/.ssh`, `~/.aws`, `~/.gnupg`) stay denied.

### 1. Choose Models, Preview, and Install Profiles

Run from the toolkit directory:

```bash
chmod +x setup-model-choices.sh setup-global-model-choices.sh global-handoff-setup.sh \
         recommend-models.py compare_opencode_runs.py active_compute_time.py \
         guard-project.py zdrcompliant-model-search.sh show-model-setup.py
```

> **Deprecated:** `setup-global-model-choices.sh` still works (a deprecation
> warning is printed) but is superseded by `setup-model-choices.sh`, which is
> **project-local by default**; pass `--global` for the old global behavior.
> Examples below use the recommended `setup-model-choices.sh`; the old name
> remains valid during the deprecation window.

Recommended first: let `recommend-models.py` analyze your recent sessions. With no session IDs it uses the **20 most recent root sessions** (use `--recent N` for a different count, or `--recent 0` for all):

```bash
./recommend-models.py
```

Review the ranked table, then designate ranks and save:

```bash
./recommend-models.py --complex-model <complex-rank> --routine-model <routine-rank> \
    --explore-model <explore-rank> --output candidate_models.json
```

Validate the saved choices against the live catalog:

```bash
./recommend-models.py --check-file candidate_models.json
```

If OpenCode has no sessions yet, run a few commands first; otherwise skip this step to use the built-in defaults. Model pricing requires network access (or a cache; see §5).

Preview the profile change, then install it (project-local by default; add
`--global` to target `~/.config/opencode/opencode.jsonc`):

```bash
./setup-model-choices.sh --models-file candidate_models.json --dry-run
./setup-model-choices.sh --models-file candidate_models.json
```

Omit `--models-file` to install the built-in default profile. The default mode deep-merges model-owned keys (it does not touch permissions, compaction, or the `build` agent). Use `--strict` to abort when template values differ from existing values, `--with-profile-defaults` to also add compaction defaults and disable the `build` agent, or `--overwrite` to overwrite model-owned keys while preserving other configuration keys.

### 2. Install Slash Commands (Choose One Scope)

- **Global (all repositories):**

  ```bash
  ./global-handoff-setup.sh --dry-run
  ./global-handoff-setup.sh
  ```

- **Project-local (run inside a specific repository root):**

  ```bash
  TOOLKIT_DIR="$HOME/opencode-toolkit"
  mkdir -p .opencode/commands
  cp "$TOOLKIT_DIR/handoff.md" \
     "$TOOLKIT_DIR/resume.md" \
     "$TOOLKIT_DIR/handoff-auto.md" \
     "$TOOLKIT_DIR/resume-auto.md" \
     "$TOOLKIT_DIR/guard-project.md" \
     .opencode/commands/
  chmod 644 .opencode/commands/*.md
  ```

Do not remove TUI state as part of the standard installation. If a stale model selection causes problems, use the backed-up reset procedure in Step 3 below.

### 3. Daily Loop (`2 Milestones = 1 Session`)

1. **Launch and pick a tier:** Run `opencode`, then press **Tab** before your first prompt to choose **`complex`** for multi-file or difficult work, or **`routine`** for deterministic tasks.
2. **Resume:** Use `/resume` after a `/handoff` checkpoint, or `/resume-auto` after a `/handoff-auto` checkpoint.
   3. **Execute:** Finish up to two milestones, keeping the session under approximately 40 assistant turns and avoiding `@general` sub-agents.
   4. **Handoff and exit:** Run the matching handoff command, exit OpenCode, and start a fresh session for the next pair of milestones.

The auto variants add a `ROUTINE` or `COMPLEX` routing hint for use with `openrouter/auto` or `openrouter/auto-code`. The hint guides the assistant; it does not guarantee router model selection, cache behavior, or reasoning-token savings.

## 1. Repository Layout & File Roles

Keep all toolkit files together in one folder (for example, `~/opencode-toolkit/`). Notice that `global-handoff-setup.sh` reads `handoff.md`, `resume.md`, `handoff-auto.md`, `resume-auto.md`, `guard-project.md`, `adopt-best-practices.md`, `review-design.md`, `review-code.md`, and `ux-review.md` from its own directory (`SCRIPT_DIR`), and the Python analytics scripts import `opencode_sessions.py` from the same folder.

| File | Category | Purpose |
| ----- | ----- | ----- |
| `setup-vibe.sh` | Setup | One-command greenfield setup for new projects. Auto-selects models (frontier/cheap tiers), installs guardrails, installs optional commands, and validates the final config. No flags needed for first-time use; supports `--dry-run`, `--yes-apply`, `--global-models`, `--global-commands`, and other options for repeat runs. Gracefully falls back from session metrics → catalog → hardcoded defaults if network is unavailable. **Recommended for first-time users.** |
| `setup-model-choices.sh` | Installer | **Recommended** wrapper that installs model choices into the **project-local** `opencode.jsonc` by default (pass `--global` for `~/.config/opencode/opencode.jsonc`). Model-only by default (`model`, `small_model`, `complex`/`routine`/`explore` profiles); does not modify permissions, compaction, or the `build` agent. `--with-profile-defaults` adds compaction and disables `build`. Forwards `--models-file`, `--dry-run`, `--overwrite`, `--strict`, and `--project-root`; rejects `--config` (use the deprecated script for a custom path). |
| `setup-global-model-choices.sh` | Installer (deprecated) | Legacy installer. Safely deep-merges (or overwrites model-owned keys with `--overwrite`, preserving other keys) the `complex` / `routine` Tab profiles and cheap `@explore` sub-agent pinning into `~/.config/opencode/opencode.jsonc` with schema pre-validation and backups. Supports `--local`/`--global`/`--project-root`, `--with-profile-defaults`, and `--config <path>`. Prints a deprecation warning; use `setup-model-choices.sh` instead. Scheduled for removal in v3.0.0. |
| `show-model-setup.py` | Viewer | Read-only report of configured models: global, project-local, and merged effective config, plus optional TUI state. Flags: `--global`, `--local`, `--effective`, `--state` (additive), `--json`, and `--project-root`. Honors `XDG_CONFIG_HOME`/`XDG_STATE_HOME`/`SNAP_REAL_HOME`. |
| `global-handoff-setup.sh` | Installer | Installs the command catalog into `~/.config/opencode/commands/` with `644` permissions, timestamped backups of changed files, and collision handling for customized files (`--skip-customized`, `--on-conflict backup|skip|ask`, `--version`). |
| `setup-handoff.sh` | Installer | Installs the same command catalog into `./.opencode/commands/` (local scope) with the same collision handling/options; `--exclude` adds `.opencode/` and `.handoff.md` to `.git/info/exclude`. |
| `handoff.md` & `resume.md` | Slash Commands | Standard checkpoint pair (< 350 words) with an explicit `Active File Map` (`path:start-end`) so fresh sessions read target files directly without `@explore` scans. |
| `handoff-auto.md` & `resume-auto.md` | Slash Commands | Variants that add a `## Routing Hint` (`ROUTINE` vs. `COMPLEX`) for sessions using `openrouter/auto` or `openrouter/auto-code`. |
| `opencode_config.py` | Shared Library | Centralized configuration utilities: JSONC parsing (`strip_jsonc`), recursive merging (`deep_merge`), timestamped backups (`backup_file`), config validation (`validate_config_with_opencode_cli`), and candidate schema validation (`validate_candidates`). Also exports `CANDIDATE_MODELS` (14 curated models) and `MODEL_TIERS` (frontier/cheap partitions). Used by installers and `recommend-models.py`. |
| `opencode_sessions.py` | Shared Library | Read-only SQLite helper module used by the three analytics scripts to expand child sessions and compute assistant-message intervals. |
| `guard-project.py` | Setup | Re-runnable project guard: creates `.scratch/{tmp,cache,toolchains,logs}`, gitignores `/.scratch/`, merges the OpenCode permission policy (V1 `permission` or V2 `permissions`, auto-detected), and writes `docs/agent-policy.md` plus `docs/engineering-practices.md`; `--install-commands` additionally installs command templates through the same catalog installer (backs up changed files, reports collisions, and exits non-zero if a template is missing). |
| `toolkit_version.py` | Utility | Prints the toolkit and detected OpenCode versions (`--json`, `--major`); setup and guard entry points also accept `--version`. |
| `guard-project.md` | Slash Command | Asks the agent to run `guard-project.py` (preview first) to initialize or refresh guardrails in the current project. |
| `adopt-best-practices.md` | Slash Command | Asks the agent to recommend project-specific SWE best practices + human-in-the-loop gates (grounded in `docs/agent-policy.md`) and, after human approval, file the drafted GitHub issues. Advisory only; never edits code/CI or merges/tags. |
| `review-design.md` | Slash Command | Read-only design/architecture review challenging assumptions, failure modes, spec deviations, and test gaps; must state self-review vs independent review and never replaces human approval. |
| `review-code.md` | Slash Command | Read-only code review with the same lens plus `path:line` evidence, distinguishing self-review from independent review. |
| `ux-review.md` | Slash Command | Evidence-required UX review covering accessibility, keyboard/screen-reader use, loading/empty/error states, copy/i18n, permissions/consent, and docs; human approval via PR/design record/checklist, no automated score. |
| `recommend-models.py` | Telemetry & Audit | Audits configured slugs against OpenRouter's live catalog and simulates costs across candidate models using recorded token buckets. Five optimization modes: `--optimize-for cheapest` (Regime 1 for all roles, cost minimization), `--optimize-for balanced` (Regime 2 median for complex/routine, Regime 1 for explore, **recommended default**), `--optimize-for optimal` (Regime 3 for complex, Regime 2 for routine, Regime 1 for explore), `--optimize-for open-weighted` (prioritize open-source with fallback cascade), `--optimize-for maxxed` (Regime 3 for all roles, maximum capability). Features: `--engine-select` (regime-based auto-selection), `--rank-select` (role-aware rank defaults), `--catalog-only` (price-only ranking), `--top N` (limit summary output), and automatic fallback from session metrics to catalog to hardcoded defaults. Exit code 3 signals catalog unavailability for graceful degradation. ZDR filtering is on by default; pass `--no-zdr-ok` to include non-ZDR models. Selection is saved by a selection mode: use `--complex-model <rank> --routine-model <rank>` (optionally `--explore-model <rank>`) or `--rank-select`, with `--output PATH` (default `candidate_models.json`) to write the sidecar, then `--check-file candidate_models.json` to re-validate it. `--catalog-cache <path>` caches the catalog and `--offline` reuses it. Simulations are estimates, not actual charges. |
| `compare_opencode_runs.py` | Telemetry | Lists recent sessions (`--list`) with recorded cost, working directory, and a total-cost footer, optionally filtered by `--days N` or `--dir`; `--estimate-auto-cost SLUG` estimates the missing cost of zero-cost `openrouter/auto` messages. Also compares recorded token/cost fields, cache-rate estimates, and root-assistant interval sums between a continuous session and handoff sessions. |
| `active_compute_time.py` | Telemetry | Reports overlapping (`union`) versus raw (`sum`) assistant-message wall-clock intervals. These are observational durations, not guaranteed LLM execution time. |
| `zdrcompliant-model-search.sh` | Utility | Quick read-only search for the cheapest tool-capable models with Zero Data Retention endpoints. Pass `--all` to include models without tool support. Requires network access; no files are modified. |
| `select-openrouter-models-optimized-for-cost.py` | Deprecated | Generates an `openrouter/auto-code` config and prints a deprecation warning. **Superseded** by the pinned flow: `recommend-models.py --engine-select --output candidate_models.json` then `setup-model-choices.sh`. `auto-code` can fail when OpenRouter's routing pool rejects restricted slugs, so prefer the pinned `complex` / `routine` setup. Scheduled for removal in v3.0.0. |

## 2. Detailed Workstation & Repository Setup

### Step 1: Model Profile Details

The Quickstart installer (`setup-vibe.sh`) configures `complex` (`openrouter/anthropic/claude-sonnet-4.6`, amber badge) and `routine` (`openrouter/deepseek/deepseek-v4.1-flash-1017`, green badge) as `primary` Tab-switchable agents, and pins `small_model` and `@explore` to `deepseek/deepseek-v4.1-flash-1017`. It requests `--with-profile-defaults` from `setup-model-choices.sh` to also disable `build` for a clean Tab cycle and set a compaction policy (`auto: true`, keep 15 000 tokens, 20 % buffer). Permission guardrails, including `@general` denial and `@explore` restrictions, are owned by `guard-project.py`.

By default, `setup-model-choices.sh` changes only model-owned keys and deep-merges into an existing `opencode.jsonc`, or reads an existing `opencode.json` when `opencode.jsonc` is absent. `--strict` aborts when the template would override different existing values. `--overwrite` overwrites model-owned keys while preserving other configuration keys. Existing configuration files are backed up before installation; see Backup and Recovery below.

### Step 2: Command Scope and Local Git Excludes

Global installation makes all four handoff/resume commands available across repositories. Project-local installation keeps them scoped to one working directory and allows project-specific test commands, turn ceilings, or handoff rules without changing other projects.

When both scopes contain a command with the same name, OpenCode normally prioritizes `.opencode/commands/` in the current working directory over `~/.config/opencode/commands/`. Confirm this behavior on your installed OpenCode version.

To hide `.opencode/` or `.handoff.md` locally without modifying the shared `.gitignore`, run this inside the target Git repository:

```bash
EXCLUDE_FILE="$(git rev-parse --git-path info/exclude)"
mkdir -p "$(dirname "$EXCLUDE_FILE")"
touch "$EXCLUDE_FILE"
grep -qxF '.opencode/' "$EXCLUDE_FILE" || printf '\n.opencode/\n' >> "$EXCLUDE_FILE"
grep -qxF '.handoff.md' "$EXCLUDE_FILE" || printf '.handoff.md\n' >> "$EXCLUDE_FILE"
```

### Step 3: Optional Ignore Rules and Backed-Up TUI State Reset

To hide untracked `.handoff.md` files globally, respect an existing Git `core.excludesFile` setting and otherwise use Git's XDG default:

```bash
GLOBAL_IGNORE="$(git config --global --path core.excludesFile || true)"
GLOBAL_IGNORE="${GLOBAL_IGNORE:-${XDG_CONFIG_HOME:-$HOME/.config}/git/ignore}"
mkdir -p "$(dirname "$GLOBAL_IGNORE")"
touch "$GLOBAL_IGNORE"
grep -qxF '.handoff.md' "$GLOBAL_IGNORE" || printf '\n.handoff.md\n' >> "$GLOBAL_IGNORE"
```

Ignore rules do not untrack files already tracked by Git. Check with `git ls-files --error-unmatch .handoff.md`; if it is tracked, deliberately decide whether your team wants to commit handoffs or remove the file from the index.

If OpenCode repeatedly starts with a stale model selection, exit OpenCode and rename rather than delete its state file:

```bash
STATE_FILE="${XDG_STATE_HOME:-$HOME/.local/state}/opencode/model.json"
if [ -f "$STATE_FILE" ]; then
  BACKUP_FILE="$STATE_FILE.$(date +%Y%m%d-%H%M%S).bak"
  mv "$STATE_FILE" "$BACKUP_FILE"
  printf 'Saved TUI state to %s\n' "$BACKUP_FILE"
fi
```

The next launch uses the configured default profile. To recover the previous selection, exit OpenCode and move the selected backup back to `model.json`.

Before launching OpenCode in a repository, check for a project `./opencode.jsonc` that overrides your global model settings, especially an old generated configuration using `openrouter/auto-code`.

## 3. Day-to-Day Coding Workflow

1. **Launch and pick your model tier (`Tab`):** Run `opencode` in your repository root. Before sending your first prompt, press **Tab** to select:
   - **`complex`** (amber): multi-file refactors, architecture, and tricky debugging.
   - **`routine`** (green): single-file edits, unit tests, CLI scripts, and deterministic fixes.

   Avoid switching model families mid-session unless necessary. A switch can reduce or invalidate prompt-cache reuse, depending on the provider and models.

2. **Resume existing work:** If `.handoff.md` exists in the repository root, use the command matching the checkpoint format:
   - `/resume` for a handoff written by `/handoff`.
   - `/resume-auto` for a handoff written by `/handoff-auto` and containing a `## Routing Hint`.

   Resume applies `## Access & Environment Constraints` (workspace boundary, `.scratch/`, external `ask` protocol) before `git status -s`, then reads the exact `path:start-end` ranges in `## Active File Map`, and executes `## Immediate Next Step` without an exploratory repository scan.

   3. **Stick to two milestones:** Keep edits in the main session, do not delegate to `@general`, and stop once both milestones pass verification or the session reaches approximately 40 assistant turns.

4. **Checkpoint and exit:** Run `/handoff` or `/handoff-auto`, matching the resume command you intend to use. Confirm the updated file map and verification command, then exit OpenCode before starting the next milestone.

    The auto checkpoint's routing hint is advisory metadata for the assistant and auto-router workflow. It does not prove which model served a request or how many reasoning tokens were used.

## 4. Workflows by Scenario

Choose the workflow that matches your starting context, then follow the tool sequence to initialize guardrails, audit models, install profiles, and set up commands.

### Scenario A: Greenfield Project (Recommended: One-Command Setup)

**Goal:** Create a new project from scratch with the toolkit configured from day one.

**Quickest path (recommended for first-time users):**

1. **Create the project directory:**
   ```bash
   mkdir -p my-project
   cd my-project
   git init
   ```

2. **Run one-command setup:**
   ```bash
   bash /path/to/toolkit/setup-vibe.sh
   ```
   
   This single command:
   - Runs `guard-project.py` to create `.scratch/` and merge permissions ✓
   - Auto-selects models using `recommend-models.py --engine-select` ✓
   - Installs model choices into `opencode.jsonc` ✓
   - Installs slash commands into `.opencode/commands/` ✓
   - Validates the final config ✓
   
   It will show you a dry-run plan first. Answer `Y` to confirm.
   
   Network is optional: if OpenRouter is unreachable, it falls back to built-in defaults.

3. **Begin work:**
   ```bash
   opencode
   # (press Tab to pick `complex` or `routine`, then start your first prompt)
   ```

**Alternative: Manual setup (more control)** — if you need to customize model selection or install globally:

1. **Create the project directory:**
   ```bash
   mkdir -p my-project
   cd my-project
   git init
   ```

2. **Initialize guardrails** (creates `.scratch/`, merges permissions, writes policy):
   ```bash
   python3 /path/to/toolkit/guard-project.py --dry-run
   python3 /path/to/toolkit/guard-project.py --install-commands
   ```
   This installs handoff/resume commands locally in `.opencode/commands/`.

3. **Choose models** (optional; uses built-in defaults if no sessions yet):
   ```bash
   # Only if OpenCode has prior sessions to analyze:
   /path/to/toolkit/recommend-models.py
   /path/to/toolkit/recommend-models.py --complex-model <rank> --routine-model <rank> --output candidate_models.json
   /path/to/toolkit/setup-model-choices.sh --models-file candidate_models.json --dry-run
   /path/to/toolkit/setup-model-choices.sh --models-file candidate_models.json
   ```

4. **Begin work:**
   ```bash
   opencode
   # (press Tab to pick `complex` or `routine`, then start your first prompt)
   ```

---

### Scenario B: Prepared Repo (New Setup, No Existing Commands)

**Goal:** Add toolkit initialization to an existing repository with no OpenCode commands yet.

**Tool sequence:**

1. **Initialize guardrails:**
   ```bash
   cd /path/to/repo
   python3 /path/to/toolkit/guard-project.py --dry-run
   python3 /path/to/toolkit/guard-project.py
   ```
   
   Optionally, install local commands at the same time:
   ```bash
   python3 /path/to/toolkit/guard-project.py --install-commands
   ```

2. **Audit and choose models** (global configuration):
   ```bash
   /path/to/toolkit/recommend-models.py --recent 5
   # Review the ranked table, then save your choices:
   /path/to/toolkit/recommend-models.py --recent 5 \
       --complex-model 2 --routine-model 1 --explore-model 3 \
       --output candidate_models.json
   /path/to/toolkit/recommend-models.py --check-file candidate_models.json
   /path/to/toolkit/setup-model-choices.sh --global --models-file candidate_models.json --dry-run
   /path/to/toolkit/setup-model-choices.sh --global --models-file candidate_models.json
   ```

3. **Install global commands** (makes all repos):
   ```bash
   /path/to/toolkit/global-handoff-setup.sh --dry-run
   /path/to/toolkit/global-handoff-setup.sh
   ```
   
   Or, keep commands local to this repo (do this inside the repo root):
   ```bash
   # (Already done if you used --install-commands in step 1)
   ```

4. **Start development:**
   ```bash
   cd /path/to/repo
   opencode
   # (pick your tier, then work)
   ```

---

### Scenario C: Existing Repo with Outdated or Missing Commands

**Goal:** Refresh or add missing command templates to a repository that already has `.opencode/commands/` or global commands.

**Tool sequence:**

1. **Inspect the current state:**
   ```bash
   cd /path/to/repo
   ls .opencode/commands/ 2>/dev/null || echo "No local commands; checking global scope..."
   # or check ~/.config/opencode/commands/ for global scope
   ```

2. **Re-run the guard** (safe to re-run; re-merges permissions):
   ```bash
   python3 /path/to/toolkit/guard-project.py --dry-run
   python3 /path/to/toolkit/guard-project.py --install-commands
   ```
   
   This updates `.opencode/commands/` with the latest templates.

3. **Optionally refresh model choices** (if prices have drifted):
   ```bash
   /path/to/toolkit/recommend-models.py --recent 10 --no-zdr-ok
   /path/to/toolkit/recommend-models.py --recent 10 \
       --complex-model <rank> --routine-model <rank> --output candidate_models.json
   /path/to/toolkit/setup-model-choices.sh --global --models-file candidate_models.json --dry-run
   /path/to/toolkit/setup-model-choices.sh --global --models-file candidate_models.json
   ```

4. **Resume work:**
   ```bash
   cd /path/to/repo
   opencode
   # (The `/resume` or `/resume-auto` commands should now be available)
   ```

---

### Scenario D: Multi-Repo or Team Environment

**Goal:** Set up the toolkit across multiple repositories or for a team, with shared guardrails and model choices.

**Tool sequence:**

1. **Install globally once** (from toolkit directory):
   ```bash
   /path/to/toolkit/global-handoff-setup.sh --dry-run
   /path/to/toolkit/global-handoff-setup.sh
   ```
   
   This installs handoff/resume commands to `~/.config/opencode/commands/` for all repositories.

2. **Choose models once** (for all projects):
   ```bash
   /path/to/toolkit/recommend-models.py --recent 20
   /path/to/toolkit/recommend-models.py --recent 20 \
       --complex-model 1 --routine-model 2 --explore-model 3 \
       --output candidate_models.json
   /path/to/toolkit/recommend-models.py --check-file candidate_models.json
   /path/to/toolkit/setup-model-choices.sh --global --models-file candidate_models.json --dry-run
   /path/to/toolkit/setup-model-choices.sh --global --models-file candidate_models.json
   ```
   
   These settings apply globally; all OpenCode sessions will use the selected models.

3. **Initialize each project's guardrails individually:**
   ```bash
   cd /path/to/repo1
   python3 /path/to/toolkit/guard-project.py --dry-run
   python3 /path/to/toolkit/guard-project.py
   
   cd /path/to/repo2
   python3 /path/to/toolkit/guard-project.py --dry-run
   python3 /path/to/toolkit/guard-project.py
   # ... repeat for each repo
   ```
   
   Each project gets its own `.scratch/`, `.gitignore`, and `docs/agent-policy.md`, but all share the global model profile.

4. **Document shared practices** (optional):
   - Create a team wiki or document describing when to use `complex` vs `routine` tiers.
   - Share a `.handoff.md` template via your shared repository or documentation.
   - Use the printed backups (from installers) to establish known-good configurations.

5. **In each project, start work:**
   ```bash
   cd /path/to/repo
   opencode
   # (pick your tier)
   /resume  # (if resuming from a prior handoff)
   ```

---

### Scenario E: CI/CD or Air-Gapped Environments

**Goal:** Use the toolkit in environments with no network access or restricted connectivity, or as part of a CI pipeline.

**Tool sequence:**

1. **Prepare the catalog on a machine with network access:**
   ```bash
   /path/to/toolkit/recommend-models.py --recent 20 \
       --catalog-cache ~/.cache/opencode-model-sim/catalog.json
   ```
   
   This fetches and caches the OpenRouter model catalog locally.

2. **Copy the cache to your air-gapped environment:**
   ```bash
   # From your connected workstation:
   rsync -av ~/.cache/opencode-model-sim/ remote:/home/user/.cache/opencode-model-sim/
   # Or via USB/manual transfer for fully isolated networks.
   ```

3. **In the air-gapped environment, audit with the cached catalog:**
   ```bash
   /path/to/toolkit/recommend-models.py --check-file candidate_models.json \
       --catalog-cache ~/.cache/opencode-model-sim/catalog.json \
       --offline
   ```
   
   This validates your model choices without contacting OpenRouter.

4. **For CI pipelines, run offline tests only:**
   ```bash
   cd /path/to/toolkit
   python3 -m pytest -q
   # (All tests are offline by default and require no credentials.)
   ```

5. **Validate syntax and configuration offline:**
   ```bash
   cd /path/to/toolkit
   bash -n ./*.sh
   python3 -m py_compile ./*.py
   
   # Optionally, inject a local or cached catalog into the config:
   /path/to/toolkit/setup-model-choices.sh --models-file candidate_models.json
   ```

6. **In restricted or batch environments:**
   - Handoff and resume work is still possible without network access; only model audits require the catalog.
   - Use pre-generated `.handoff.md` files from your workstation to coordinate work.
   - Telemetry scripts (`compare_opencode_runs.py`, `active_compute_time.py`) read the local OpenCode database and require no network.

---

### Choosing Between Project-Local and Global Commands

| Aspect | Project-Local (`.opencode/commands/`) | Global (`~/.config/opencode/commands/`) |
| ------ | ------ | ------ |
| **Scope** | This repository only. | All repositories. |
| **Setup time** | Per-project; `--install-commands`. | Once; `global-handoff-setup.sh`. |
| **Customization** | Yes; can override global commands or add project-specific ones. | Shared by all projects. |
| **Team use** | Each team member installs independently or commits templates to the repo. | Shared workstation or team config sync. |
| **Priority** | OpenCode prefers local over global if both exist. | Fallback when no local commands. |
| **Removal** | Delete `.opencode/commands/` to disable. | Use `global-handoff-setup.sh` to uninstall or manage backups. |

---

## 5. Telemetry, Benchmarking & Quarterly Maintenance

Run these commands from your toolkit directory to inspect session costs and keep model slugs up to date:

- **List recent sessions in a project directory:**

  ```bash
  ./compare_opencode_runs.py --list --dir /path/to/your/repo
  ./compare_opencode_runs.py --list --days 30
  ./compare_opencode_runs.py --list --days 30 --json
  ```

  Each row reports the session's recorded cost, turns, compute time, and working directory, with a total-cost footer. `--days N` restricts the list to sessions created in the last `N` days and (unless `--limit` is also given) shows all of them; `--limit N` still caps the row count. `--json` prints `{schema_version, count, sessions:[…]}` to stdout, with each numeric field as a `{value, unit}` object and a full `directory` string. Warnings go to stderr, so stdout stays machine-parseable. Cost is the sum of recorded per-message `cost`; older sessions that predate that field can show `$0.0000`.

- **Estimate missing cost for `openrouter/auto` sessions:**

  ```bash
  ./compare_opencode_runs.py --list --days 2 \
      --estimate-auto-cost deepseek/deepseek-v4.1-flash-1017
  ```

  OpenCode records `cost: 0` when the router model is `openrouter/auto` because the resolved model is not stored locally. `--estimate-auto-cost SLUG` prices those zero-cost auto messages from their token buckets using the catalog price of `SLUG`, adds an `EST` column, and reports an estimated total. This is an estimate, not an invoice: auto-router may have selected a different model, and exact per-request cost cannot be recovered without stored generation IDs. Use `--catalog-cache`/`--offline` to reuse a cached catalog.

- **Compare a continuous run against a series of handoff sessions:**

  ```bash
  ./compare_opencode_runs.py -c <continuous_ses_id> -H <handoff_ses_1> <handoff_ses_2> <handoff_ses_3>
  ./compare_opencode_runs.py -c <continuous_ses_id> -H <handoff_ses_1> <handoff_ses_2> <handoff_ses_3> --json
  ```

  `--json` prints `{schema_version, cost_saved_usd:{value,unit}, metrics:[{label,unit,continuous,handoff,delta_pct}]}`.

- **Measure overlapping versus raw assistant-message intervals:**

  ```bash
  ./active_compute_time.py --mode union <ses_id_1> <ses_id_2>
  ```

- **Run a model audit and cost simulation every 2–3 months or on `404` slug errors:**

  ```bash
  ./recommend-models.py --check-config
  ./recommend-models.py <ses_id_1> <ses_id_2>
  ./recommend-models.py <ses_id_1> <ses_id_2> --no-zdr-ok
  ```

  ZDR (Zero Data Retention) filtering is **on by default**. Pass `--no-zdr-ok` to include models that are not on a ZDR endpoint. Without an API key, ZDR filtering uses the public `/endpoints/zdr` catalog and does not restrict results to models available to your account; set `OPENROUTER_API_KEY` or store credentials in `~/.local/share/opencode/auth.json` to also query your account catalog.

  `--check-config` checks configured models against OpenRouter's live catalog and exits non-zero when configured slugs are unavailable or deprecated. With `--no-zdr-ok` removed (the default), it also flags configured models that are not ZDR-compliant. These commands require network access and are not part of the offline test suite.

- **Designate models by rank and save for the installer:**

  After reviewing the ranked results table, designate which rank fills the `complex` and `routine` slots — and optionally a cheaper `explore` slot — then save to a JSON sidecar:

  ```bash
  ./recommend-models.py <ses_id_1> <ses_id_2> \
      --complex-model 3 --routine-model 1 --explore-model 2 \
      --output candidate_models.json
  ```

   The saved file contains `{"complex": "<model-id>", "routine": "<model-id>"}` plus optional `"explore"`, `"plan"`, and `"review"` entries. `explore` drives `small_model` and the explore profile; if omitted, both fall back to `routine`. When present, `plan` sets the `plan` agent model, and `review` sets the `review` agent model (mode `primary`, with a default review description) — useful for pinning cheaper or faster models for planning and review. See `candidate_models.example.json` for the expected shape. Omit the session IDs to automatically use the most recent root sessions (`--recent N`, default 20; `--recent 0` for all). Verify it looks correct before proceeding to the installer.

- **Choose an optimization mode (cost regimes) for model selection:**

  `recommend-models.py` applies different strategies based on team priorities and cost constraints. Five modes are available via `--optimize-for`:

  | Mode | Strategy | Use Case | Regime Budget | Regime Routine | Regime Explore |
  |------|----------|----------|---|---|---|
  | `cheapest` | Cost minimization everywhere | Budget-constrained teams, MVP | Regime 1 (<$1/M) | Regime 1 | Regime 1 |
  | `balanced` | Best cost-per-capability per role (default) | Most teams; economical + quality | Regime 2 ($0.3–$3/M, median) | Regime 2 (median) | Regime 1 (cheapest) |
  | `optimal` | Quality-first where it matters | Quality-critical code, R&D | Regime 3 (>$3/M, cheapest) | Regime 2 (median) | Regime 1 (cheapest) |
  | `open-weighted` | Open-source priority with fallback | Privacy/licensing requirements | Regime 2 open-source, cascade ↓ | Regime 2 open-source, cascade ↓ | Regime 1 open-source, cascade ↓ |
  | `maxxed` | Maximum capability, cost-agnostic | Mission-critical systems | Regime 3 | Regime 3 | Regime 3 |

  **Three cost regimes** partition models by catalog pricing:
  - **Regime 1 (Budget):** < $1/M (e.g., glm-5.3-flash @ $0.15/M, deepseek-v4.1-flash @ $0.25/M)
  - **Regime 2 (Sweet Spot):** $0.3–$3/M (e.g., deepseek-v3.2 @ $0.39/M frontier, qwen3.5-397b @ $2.83/M frontier)
  - **Regime 3 (Premium):** > $3/M (e.g., claude-sonnet @ $12/M, claude-opus @ $20/M)

  Example: select `balanced` mode (recommended default), which provides cost-conscious but quality-aware defaults:

  ```bash
  ./recommend-models.py <ses_id_1> <ses_id_2> --optimize-for balanced \
      --complex-model 3 --routine-model 1 --explore-model 2 \
      --output candidate_models.json
  ```

  **Sub-agent adaptation:** If historical sessions show heavy sub-agent usage (> 50% sub-agent turns), `balanced` and `optimal` modes automatically downgrade the `explore` model to the cheapest option in Regime 1 to reduce sub-agent cost amplification. This adaptation reads `~/.local/share/opencode/opencode.db` and gracefully skips if unavailable.

  **Open-weighted fallback cascade:** `open-weighted` mode prioritizes open-source models in the target regime. Open-source status is detected from catalog metadata (`is_open_weight`, then `hugging_face_id`) with the legacy slug allowlist as a fallback for old/offline caches. If no open-source is available, it cascades through lower regimes (Regime 3 → 2 → 1) until it finds one, or falls back to closed-source as a last resort.

- **Cache the catalog for repeat or offline runs:**

  ```bash
  ./recommend-models.py <ses_id_1> --catalog-cache ~/.cache/opencode-model-sim/catalog.json
  ./recommend-models.py --check-file candidate_models.json --offline
  ```

  `--catalog-cache <path>` stores the fetched catalog with its source URL, ZDR/account mode, and fetch time. A cache younger than `--max-cache-age-hours` (default 24) is reused; `--refresh-catalog` forces a live fetch. `--offline` uses only the cache (at the default XDG cache path unless `--catalog-cache` is given) and never contacts OpenRouter; it fails clearly if no fresh, compatible cache exists. The source and age are reported on stderr.

- **Validate saved model choices against the live catalog:**

  Saved slugs can be deprecated or removed between the simulation and install. Run the file check before handing it to the installer:

  ```bash
  ./recommend-models.py --check-file candidate_models.json
  ```

  `--check-file` exits non-zero if any saved slug is no longer in the live catalog (or, by default, lacks a ZDR endpoint), so it can gate CI or a pre-install step. It requires network access and is not part of the offline test suite.

- **Apply saved model choices to the project or global config:**

  ```bash
  ./setup-model-choices.sh --models-file candidate_models.json --dry-run
  ./setup-model-choices.sh --models-file candidate_models.json
  # add --global to target ~/.config/opencode/opencode.jsonc
  ```

  `--models-file` substitutes the saved slugs into the installer template for `model`, `small_model`, and the `complex`/`routine`/`explore` profiles (and the optional `plan`/`review` agents) before merging into the target `opencode.jsonc` (project-local by default). When the file has an `"explore"` key, it is used for `small_model` and the explore profile; otherwise both fall back to `routine`. Existing merge, backup, and validation behaviour is unchanged.

- **Quickly search ZDR-compliant models (read-only):**

  ```bash
  ./zdrcompliant-model-search.sh
  ./zdrcompliant-model-search.sh --all
  ```

  Lists tool-capable models with Zero Data Retention endpoints, cheapest first. It uses `OPENROUTER_API_KEY` or the local OpenCode auth file when present to also show models available to your account; `--all` includes models without tool support. This helper only reads catalogs and requires network access.

## 6. Metric and Cost Assumptions

Telemetry is observational and depends on the OpenCode version that produced the database:

- In the observed local database, `tokens.input` is fresh, non-cached input. Token-field semantics can differ by version, so verify them before comparing databases from other releases.
- Combined token totals sum uncached input, cache reads, cache writes, output, and reasoning tokens. Cache-hit percentages are derived estimates, not provider billing data.
- Sessions with `parent_id` are treated as child or sub-agent sessions. This is a toolkit assumption, not a confirmed guarantee for every OpenCode version.
- `compare_opencode_runs.py` sums root-assistant message intervals. `active_compute_time.py` can instead report interval unions; neither measures guaranteed LLM execution time.
- Recorded comparison costs come from session data. Model-selection simulations apply catalog pricing and routing assumptions to an observed token profile, so they are estimates rather than invoices or guaranteed future costs.
- Comparisons are meaningful only when workloads are similar. Handoff and continuous sessions with different tasks do not establish a causal savings rate.

Worked example: `./compare_opencode_runs.py --list --days 14 --json` emits one entry per root session. `cost_usd.value` is the sum of recorded per-message `cost` (root plus its sub-agents), `turns` counts assistant messages, `compute_seconds` is the sum of root-assistant message durations, and `cache_hit_pct` is derived from token buckets. A session created before the cutoff is excluded even if it kept running afterward, because `--days` filters on `session.time_created`.

## 7. Backup and Recovery

The installers print each backup path before installing. Keep those paths; backups are created only for files that already existed, so a first-time installation has no earlier version to restore.

Command installers back up only files whose content differs from the current toolkit template; unchanged files are skipped without creating a new backup. For a customized or older command file, the installer reports a name collision and backs it up before updating by default; use `--skip-customized` (or `--on-conflict skip`) to preserve it, or `--on-conflict ask` to decide interactively. Descriptions shared with another existing command are reported as description collisions, and files with different names are never overwritten.

- Model-configuration backups: `${XDG_CONFIG_HOME:-$HOME/.config}/opencode/backups/` (project-local model backups go under `<project>/.scratch/cache/model-choices-backups/`).
- Global command backups: `${XDG_CONFIG_HOME:-$HOME/.config}/opencode/commands/backups/`.
- Project command backups: `<project>/.opencode/commands/backups/`.
- Configuration backups can contain credentials or other sensitive settings. Do not commit or share them, and retain their restricted permissions.

Restore a configuration using the exact backup filename printed by the installer:

```bash
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode"
BACKUP="$CONFIG_DIR/backups/opencode.jsonc.YYYYMMDD-HHMMSS.bak"
cp -p "$BACKUP" "$CONFIG_DIR/opencode.jsonc"
PYTHONPATH=/path/to/toolkit python3 -m vibe_toolkit.config_io validate "$CONFIG_DIR/opencode.jsonc"
```

The toolkit validator picks the right OpenCode mode for your installed version
(`debug config --pure` on v1, `--standalone` on v2) and skips cleanly when the
CLI is unavailable.

If the installer created `opencode.jsonc` while your previous configuration was only `opencode.json`, move the new `opencode.jsonc` aside before restoring `opencode.json`; otherwise the new file may continue to take precedence.

Restore an individual global command similarly:

```bash
COMMAND_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/commands"
BACKUP="$COMMAND_DIR/backups/resume.md.YYYYMMDD-HHMMSS.bak"
cp -p "$BACKUP" "$COMMAND_DIR/resume.md"
```

For a first-time installation, rollback means removing only the newly installed files you intentionally added. For TUI state, exit OpenCode and move the selected `model.json.TIMESTAMP.bak` back to `model.json`.

## 8. Offline Validation

Run all development validation from the toolkit directory. The tests use temporary fixtures and do not require OpenRouter credentials, network access, a real OpenCode database, or changes to your real configuration.

Run the offline test suite:

```bash
python3 -m pytest -q
```

Check Python and Bash syntax, keeping Python bytecode in a temporary directory:

```bash
(
  PYCACHE_DIR="$(mktemp -d)"
  trap 'rm -rf "$PYCACHE_DIR"' EXIT
  PYTHONPYCACHEPREFIX="$PYCACHE_DIR" python3 -m py_compile ./*.py
)
bash -n ./*.sh
```

Run optional ShellCheck validation when available; otherwise report the skipped check explicitly:

```bash
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck ./*.sh
else
  printf '%s\n' 'ShellCheck unavailable; optional check skipped.'
fi
```

Validate a configuration file with the toolkit's version-aware validator (it
uses `opencode debug config --pure` on OpenCode v1 and `--standalone` on v2,
and skips cleanly when the CLI is unavailable):

```bash
PYTHONPATH=/path/to/toolkit python3 -m vibe_toolkit.config_io validate opencode.jsonc
```

The model-profile installer also validates its candidate configuration when `opencode` is installed and emits a warning instead of silently passing when the CLI is unavailable.

## 9. Troubleshooting

- **Database not found:** Pass `--db /path/to/opencode.db`. Do not point development tests at your real database.
- **Commands are unavailable:** Confirm which scope you installed, check the relevant `commands/` directory, and restart OpenCode. Project-local commands apply only to that project.
- **Command collision warning or unexpected overwrite:** Existing `.opencode/commands/` files that differ from the toolkit templates are reported as collisions and backed up before updating by default. Re-run with `--skip-customized` to preserve them, or `--on-conflict ask` to decide per file. If a template is missing, the installer exits non-zero without installing partial files.
- **Unexpected model selection:** Check for a project configuration that overrides global settings, then inspect the optional TUI state file.
- **Model returns `404` or is unavailable:** Run `./recommend-models.py --check-config` with network access and update dated model slugs deliberately.
- **Installer merge conflict:** Review the dry-run output, rerun with `--strict` to prevent overrides, or choose `--overwrite` only after preserving a known-good backup.
- **`--models-file` error or missing keys:** Confirm the file contains both `"complex"` and `"routine"` keys with non-empty model IDs (no `openrouter/` prefix). Re-run `recommend-models.py --complex-model <rank> --routine-model <rank> --output candidate_models.json` to regenerate it. If the keys are present but a slug is stale, `./recommend-models.py --check-file candidate_models.json` reports the missing model and exits non-zero.
- **`.handoff.md` still appears in Git:** It may already be tracked. Ignore rules affect only untracked files.

## 10. Compatibility & Migration

Toolkit 2.x supports OpenCode v1.19.6+ and OpenCode v2 (v2-native, v1-compatible); toolkit 1.x supports OpenCode v1 only and refuses real writes on OpenCode v2. See [`docs/compatibility.md`](docs/compatibility.md) for the full matrix and per-version behavior.

Compatibility and certified OpenCode versions are recorded in [`docs/compatibility.md`](docs/compatibility.md): minimum OpenCode v1.19.6, certified OpenCode v2.5.1. Earlier verification used Python 3.14.4, GNU bash 5.3.9, and OpenCode CLI 1.19.6 — the versions used for the config-schema validation described above. Other OpenCode releases may alter SQLite columns or token semantics.

- **Database:** scripts read only `session` and `message`; `parent_id` and `directory` are optional. Without `parent_id`, child sessions are not expanded; without `directory`, listings show `-`. Both tools open the database read-only.
- **Python:** standard library only; no third-party packages are required.
- **Version:** every setup and guard entry point (including `setup-handoff.sh` and `global-handoff-setup.sh`) accepts `--version`; `python3 toolkit_version.py [--json]` reports the toolkit and detected OpenCode versions.
- **OpenCode CLI:** `setup-model-choices.sh` (and the deprecated `setup-global-model-choices.sh`) validate the candidate config through `vibe_toolkit.config_io` under an isolated `HOME` (`debug config --pure` on OpenCode v1, `--standalone` on v2). If the CLI is missing, the installer warns and skips validation; `select-openrouter-models-optimized-for-cost.py` warns but still writes; pass `--require-validation` there to make a missing CLI fatal.
- **Permission schema:** `guard-project.py` emits V1 `permission` rules on OpenCode 1.x and automatically emits V2 `permissions`/`agents` on OpenCode 2.x. Use `--permission-format v1|v2` to override.
- **Access guardrails:** the project config denies `~/.ssh`, `~/.aws`, and `~/.gnupg` and keeps `explore` read-only. OpenCode 1.x sets `external_directory: ask`; OpenCode 2.x denies external directories and re-allows only the toolkit directory and the live OpenCode database path. Bash rules (`sudo *` deny) are defense-in-depth; use a container for hard isolation.
- **Network:** `--check-config`, `--check-file`, catalog fetches, and `zdrcompliant-model-search.sh` need network access. Use `recommend-models.py --catalog-cache <path> --offline` for repeat or air-gapped audits.

Migrating from an older setup:

1. Validate or regenerate saved choices: `./recommend-models.py --check-file candidate_models.json` (add `--offline --catalog-cache <path>` when air-gapped).
2. Preview the profile: `./setup-model-choices.sh --global --models-file candidate_models.json --dry-run`.
3. Apply and re-validate: run the installer without `--dry-run`, then validate with `PYTHONPATH=/path/to/toolkit python3 -m vibe_toolkit.config_io validate ~/.config/opencode/opencode.jsonc`.
4. To use the decoupled explore model, add an `"explore"` key (or regenerate with `--explore-model <rank>`); without it, `small_model` and the explore profile keep following `routine`.

Rollback: follow the backup and restore steps in §7. For a first-time install, remove only the files you added; for an upgrade, restore the printed `.bak` and validate with `PYTHONPATH=/path/to/toolkit python3 -m vibe_toolkit.config_io validate <config-file>`.

## Default Behavior (zero arguments)

The toolkit is opinionated: most tools produce a useful result with **no flags**. The governing doctrine (A2 hybrid):

- Local, reversible, idempotent changes may be applied by default.
- Overwrites of shared config and global/destructive changes require an explicit flag or confirmation.
- Read-only analyzers orient you instead of erroring.
- Cost-effective defaults to `balanced` (not bare cheapest); ZDR stays on.

| Tool | Zero-arg behavior | Writes? |
|------|-------------------|---------|
| `setup-vibe.sh` | Interactive local setup (plan → confirm) | after confirm |
| `setup-model-choices.sh` | Install models into project `opencode.jsonc` (local) | yes |
| `setup-global-model-choices.sh` | Deprecated; installs global config | yes |
| `setup-handoff.sh` | Install command templates into `./.opencode/commands/` | yes |
| `global-handoff-setup.sh` | Install command templates globally | yes |
| `guard-project.py` | Inside a project: apply hardened policy. Outside a project: `--dry-run` preview + guidance | in-project only |
| `recommend-models.py` | Analyze last 20 sessions; `balanced` top-3 report (no save) | no |
| `show-model-setup.py` | Show global + local + effective config (+ TUI hint) | no |
| `compare_opencode_runs.py` | Read-only recent-sessions list | no |
| `active_compute_time.py` | Measure the most recent root session (`--last N`) | no |
| `zdrcompliant-model-search.sh` | List cheapest ZDR, tool-capable models | no (network) |
| `select-openrouter-models-optimized-for-cost.py` | Deprecated; use the pinned two-step flow | yes |