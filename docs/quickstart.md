# Quickstart

Get the Vibe Toolkit working in a project in about five minutes. For detailed
setup, scenarios, telemetry, backup, offline, and troubleshooting guidance, see
[`docs/user-guide.md`](user-guide.md).

## Before you begin

- Install the toolkit using the tar.gz install guide (`INSTALL_TARBALL.md` at
  the repository root; `docs/INSTALL_TARBALL.md` in the release archive) —
  primary channel — or the Snap install guide (`INSTALL_SNAP.md` at the
  repository root; Snap channel, currently on ice and not bundled in the tar.gz
  archive).
- Check supported OpenCode versions in
  [`docs/compatibility.md`](compatibility.md) before relying on a version-specific
  configuration feature.
- Requirements are summarized in the install guides; the toolkit needs Bash,
  Python 3.10+, and Git for the optional ignore-file helpers.

## Option A: Greenfield project (recommended one-command path)

2.2.0 adds an additive `vibe` bridge launcher. Use `vibe`; legacy commands are
being removed during the v3.0.0 cleanup. For example, `vibe setup --dry-run`
and `vibe setup` replace the commands below for new workflows; `vibe --help`
lists all subcommands.

Create or enter your project and preview the setup plan first:

```bash
mkdir -p my-project && cd my-project
git init
setup-vibe.sh --dry-run       # snap: vibe-toolkit.setup-vibe --dry-run
setup-vibe.sh                 # snap: vibe-toolkit.setup-vibe
```

`setup-vibe.sh` plans and then applies the local project setup after you confirm:

- creates `.scratch/` and project guardrails, and writes the access policy;
- selects model profiles (falling back to built-in defaults if the network is
  unavailable);
- writes `opencode.jsonc` for the project, unless `--global-models` is chosen;
- installs the `workflow` commands locally (handoff/resume flavors and
  `/guard-project`), unless `--global-commands` is chosen; add
  `--install-practices` for practices commands and the wiki scaffold, and
  `--no-wiki` to omit wiki scaffold/commands;
- validates the candidate configuration when the OpenCode CLI is available.

Use `--yes-apply` for non-interactive apply or `--dry-run` to inspect the plan
without writing. Scope and flag details are in
[`docs/user-guide.md`](user-guide.md).

## Option B: Existing project or manual setup

Use this path when you need finer control or are adding the toolkit to an
existing repository.

1. **Initialize guardrails and install commands** (safe to re-run):

   ```bash
   guard-project.py --dry-run
   guard-project.py --install-commands
   ```

   `--install-commands` installs the workflow and non-wiki practices commands
   (`handoff.md`, `resume.md`, `handoff-auto.md`, `resume-auto.md`,
   `guard-project.md`, `adopt-best-practices.md`, `review-design.md`,
   `review-code.md`, and `ux-review.md`) through the single catalog installer.
   Add `--install-wiki` to install wiki-tagged commands
   (`analyse-requirements.md`, `build-user-stories.md`,
   `build-project-plan.md`, `build-design.md`) and the `wiki/`
   scaffold. Existing customized commands are backed up by default; use
   `--skip-customized` or `--on-conflict ask` to preserve them.

   Access and workspace rules are documented in
   [`docs/agent-policy.md`](agent-policy.md); schema differences between
   OpenCode versions are documented in
   [`docs/compatibility.md`](compatibility.md).

2. **Optionally choose and install model profiles:**

   ```bash
   recommend-models.py
   recommend-models.py --complex-model <rank> --routine-model <rank> \
       --output candidate_models.json
   recommend-models.py --check-file candidate_models.json
   setup-model-choices.sh --models-file candidate_models.json --dry-run
   setup-model-choices.sh --models-file candidate_models.json
   ```

   `setup-model-choices.sh` defaults to project-local configuration; add
   `--global` to target `~/.config/opencode/opencode.jsonc`. Omit
   `--models-file` to use the built-in defaults.

3. **Choose a command installation scope** (if you did not use
   `--install-commands` above):

   ```bash
   setup-handoff.sh --dry-run              # optional preview: handoff/resume commands
   setup-handoff.sh                        # apply project-local handoff/resume commands
   global-handoff-setup.sh --dry-run       # optional preview: global handoff/resume commands
   global-handoff-setup.sh                 # apply global handoff/resume commands
   ```

   See [`docs/commands.md`](commands.md) for catalog contents, command
   authoring, collision handling, and installation entry points.

## Daily loop

1. Launch `opencode` in your repository and press **Tab** before the first prompt
   to choose `complex` or `routine`.
2. Resume a previous checkpoint with `/resume` (after `/handoff`) or
   `/resume-auto` (after `/handoff-auto`).
3. Work for up to two milestones or roughly 40 assistant turns in one session.
4. Run the matching handoff command and exit; start a fresh session for the next
   pair of milestones.

The auto variants add a routing hint for `openrouter/auto` workflows; the hint
is advisory and does not guarantee router model selection or cost savings.

## Next steps

- Full workflow guide, scenarios, telemetry, backup, and troubleshooting:
  [`docs/user-guide.md`](user-guide.md)
- Commands and user-authored command format: [`docs/commands.md`](commands.md)
- Version support: [`docs/compatibility.md`](compatibility.md)
- Project guardrail reference: `guard-project.md` (repository root;
  `docs/guard-project.md` in the release archive)
- Access and engineering practices: [`docs/agent-policy.md`](agent-policy.md),
  [`docs/engineering-practices.md`](engineering-practices.md)
