# Vibe Toolkit for OpenCode

One-command setup for the OpenCode AI coding toolkit with automatic model
selection, guardrails, and slash commands.

## Choose Your Install

| Channel | Best for | Guide |
| ------- | -------- | ----- |
| **tar.gz** | Primary: any system, no snap, or custom location | [INSTALL_TARBALL.md](INSTALL_TARBALL.md) |
| **Snap** | Secondary; currently on ice | [INSTALL_SNAP.md](INSTALL_SNAP.md) |

The tar.gz channel is the primary distribution. Snap packaging is currently on
ice; use tar.gz unless you already have a working snap install. After
installing, read the full workflow guide:
[`opencode_toolkit_getting_started_guide.md`](opencode_toolkit_getting_started_guide.md).

**OpenCode v1 vs v2:** toolkit 2.x supports OpenCode v1.19.6+ and OpenCode v2;
toolkit 1.x supports OpenCode v1 only and refuses real writes on OpenCode v2.
See [`docs/compatibility.md`](docs/compatibility.md) for the full matrix.

### Snap (quick)

```bash
snap install vibe-toolkit
vibe-toolkit.setup-vibe --dry-run
vibe-toolkit.setup-vibe
```

### tar.gz (quick)

```bash
VERSION=2.0.1
BASE="https://github.com/samkamer/smk-vibe-tooling/releases/download/v${VERSION}"
curl -fLO "${BASE}/vibe-toolkit-${VERSION}.tar.gz"
mkdir -p ~/.local/opt/vibe-toolkit
tar xzf "vibe-toolkit-${VERSION}.tar.gz" -C ~/.local/opt/vibe-toolkit --strip-components=1
echo 'export PATH="$PATH:$HOME/.local/opt/vibe-toolkit/tools"' >> ~/.bashrc
source ~/.bashrc
setup-vibe.sh --help
```

## Available Commands

Snap runs commands as `vibe-toolkit.<command>`; tar.gz runs them by their plain
name (`<command>`). Each supports `--help`.

```bash
setup-vibe                # One-command greenfield setup
recommend-models          # Model selection and cost analysis
setup-model-choices       # Install model choices (project-local by default)
show-model-setup          # Show global/local/effective model config
guard-project             # Project guardrails setup
compare-opencode-runs     # Compare session costs
active-compute-time       # Report assistant message timing
zdrcompliant-model-search # Search ZDR-compliant models
```

`setup-global-model-choices` is deprecated: it still works, but prefer
`setup-model-choices` (pass `--global` for the old global-config behavior).
`setup-global-model-choices`, `select-openrouter-models-optimized-for-cost.py`,
and hidden `recommend-models.py --save`/`--auto-select` aliases are scheduled for
removal in v3.0.0.

Setup and guard entry points also accept `--version` to print the toolkit and
installed OpenCode versions (`python3 toolkit_version.py` prints the same data;
`--json` is available for scripts).

## Scenarios

### New Project (Greenfield)
```bash
mkdir my-project && cd my-project
git init
setup-vibe            # snap: vibe-toolkit.setup-vibe
```

### Existing Project
```bash
cd existing-project
setup-vibe --global-models
```

### Dry-run (No Changes)
```bash
cd my-project
setup-vibe --dry-run
# View the plan, then run without --dry-run to apply
```

## Configuration

- **Local setup (default):** writes to `.opencode/` in the current project.
- **Global setup:** `--global-models --global-commands` writes to
  `~/.config/opencode/`.

```bash
setup-vibe --global-models --global-commands
```

## Features

- **Automatic Model Selection** — analyzes recent OpenCode sessions and recommends
  frontier/cheap model tiers with cost estimates.
- **Project Guardrails** — creates `.scratch/`, merges a hardened permission
  policy, writes `docs/agent-policy.md` and `docs/engineering-practices.md`,
  and installs `.opencode/` command templates with `--install-commands`.
- **Slash Commands** — `handoff`, `handoff-auto`, `resume`, `resume-auto`,
  `guard-project`, `adopt-best-practices`, `review-design`, `review-code`, and
  `ux-review` templates. See [`docs/commands.md`](docs/commands.md) for the
  simple user-authorable command format under `.opencode/commands`.
- **Cost Analysis** — compare model costs across sessions, track active compute
  time, and find ZDR-compliant models.
- **Offline-friendly** — catalog caching with graceful fallback when the network
  or OpenCode CLI is unavailable.

## Requirements

- **Git** — project version control
- **Bash** and **Python 3.10+**
- **OpenCode** — optional but recommended (enables config validation)
  ```bash
  snap install opencode
  # or install via GitHub
  ```
- **Snap** for the snap channel; otherwise use the tar.gz channel.

## Documentation

- [`INSTALL_SNAP.md`](INSTALL_SNAP.md) — snap installation
- [`INSTALL_TARBALL.md`](INSTALL_TARBALL.md) — tar.gz installation
- [`opencode_toolkit_getting_started_guide.md`](opencode_toolkit_getting_started_guide.md) — full workflow guide (all users)
- [`docs/compatibility.md`](docs/compatibility.md) — toolkit/OpenCode compatibility matrix
- [`docs/commands.md`](docs/commands.md) — slash commands and simple user-authorable format
- [`docs/release-notes-2.0.1.md`](docs/release-notes-2.0.1.md) — v2.0.1 release notes
- [`docs/release-notes-2.0.0.md`](docs/release-notes-2.0.0.md) — v2.0.0 release notes
- [`contributors.md`](contributors.md) — contribution guide and repository protection checklist
- [`guard-project.md`](guard-project.md) — project guardrails reference
- [`SPEC.md`](SPEC.md) — technical specification (repo only)

## Troubleshooting

- **`command not found`**
  - Snap: use the full name `vibe-toolkit.setup-vibe`.
  - tar.gz: ensure `tools/` is on `PATH` (`echo $PATH`) and reload your shell.
- **`opencode CLI not found`** — the toolkit works without it but skips config
  validation. Install OpenCode to enable validation.
- More help in each install guide and via `--help`.

## Links

- GitHub: https://github.com/samkamer/smk-vibe-tooling
- Snap Store: https://snapcraft.io/vibe-toolkit
- Issues: https://github.com/samkamer/smk-vibe-tooling/issues

## License

See the GitHub repository for license details.
