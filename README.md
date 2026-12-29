# Vibe Toolkit for OpenCode

One-command setup for the OpenCode AI coding toolkit with automatic model
selection, guardrails, and slash commands.

## Choose Your Install

| Channel | Best for | Guide |
| ------- | -------- | ----- |
| **tar.gz** | Primary: any system, no snap, or custom location | [INSTALL_TARBALL.md](INSTALL_TARBALL.md) |
| **Snap** | Secondary; currently on ice | [INSTALL_SNAP.md](INSTALL_SNAP.md) |

Read the [Quickstart](docs/quickstart.md) after installing. For the full
workflow, scenarios, telemetry, backup, and troubleshooting guide, see
[`docs/user-guide.md`](docs/user-guide.md).

OpenCode version support and the compatibility matrix live in
[`docs/compatibility.md`](docs/compatibility.md); toolkit 2.x targets
OpenCode v2 while remaining compatible with supported v1 releases.

## Minimal Install

**tar.gz (primary):** download, verify, extract, and add `tools/` to `PATH` —
see [INSTALL_TARBALL.md](INSTALL_TARBALL.md) for checksum verification and
upgrading.

```bash
VERSION=2.2.0
BASE="https://github.com/samkamer/smk-vibe-tooling/releases/download/v${VERSION}"
curl -fLO "${BASE}/vibe-toolkit-${VERSION}.tar.gz"
mkdir -p ~/.local/opt/vibe-toolkit
tar xzf "vibe-toolkit-${VERSION}.tar.gz" -C ~/.local/opt/vibe-toolkit --strip-components=1
echo 'export PATH="$PATH:$HOME/.local/opt/vibe-toolkit/tools"' >> ~/.bashrc
source ~/.bashrc
```

**Snap (secondary):** see [INSTALL_SNAP.md](INSTALL_SNAP.md) for strict
confinement connections and Snap-prefixed command names.

## First Run

Preview and apply project setup:

```bash
setup-vibe.sh --dry-run       # snap: vibe-toolkit.setup-vibe --dry-run
setup-vibe.sh                 # snap: vibe-toolkit.setup-vibe
```

For an existing project or manual control, follow
[Quickstart Option B](docs/quickstart.md#option-b-existing-project-or-manual-setup).

## `vibe` CLI bridge

2.2.0 adds an additive `vibe` launcher. Use `vibe`; old commands remain
unchanged until v3.0.0.

```bash
vibe setup                    # maps setup-vibe.sh
vibe guard                    # maps guard-project.py
vibe models show              # maps show-model-setup.py
vibe models install           # maps setup-model-choices.sh (local default; --global)
vibe models recommend         # maps recommend-models.py
vibe models search            # maps zdrcompliant-model-search.sh
vibe commands --tag handoff   # maps setup-commands/setup-handoff wrappers
vibe audit compare            # maps compare_opencode_runs.py
vibe audit compute            # maps active_compute_time.py
vibe wiki-check               # maps wiki_checks
vibe version                  # maps toolkit_version.py
```

`vibe models install` does not support `--config` (use `setup-model-choices.sh`
semantics; `--global` and `--project-root` are supported).

## Choose Your Path

| Need | Start here |
| --- | --- |
| Greenfield project, fastest setup | [Quickstart](docs/quickstart.md) |
| Existing project or manual model/guard setup | [Quickstart Option B](docs/quickstart.md#option-b-existing-project-or-manual-setup) / [User Guide](docs/user-guide.md) |
| Model selection, cost analysis, and telemetry | [User Guide](docs/user-guide.md) |
| Slash commands, collisions, or custom commands | [docs/commands.md](docs/commands.md) |
| Project guardrails and access rules | [guard-project.md](guard-project.md), [docs/agent-policy.md](docs/agent-policy.md) |
| Engineering practices and HITL doctrine | [docs/engineering-practices.md](docs/engineering-practices.md) |
| Contributing or repository protections | [contributors.md](contributors.md) |

## Toolkit Entrypoints

```bash
setup-vibe.sh               # One-command setup (plan -> confirm)
recommend-models.py         # Model selection and cost analysis
setup-model-choices.sh      # Install model choices (project-local by default)
show-model-setup.py         # Show global/local/effective model config
guard-project.py            # Project guardrails setup
setup-handoff.sh            # Install local handoff/resume commands
global-handoff-setup.sh     # Install global handoff/resume commands
setup-commands.sh           # Granular command selection/status power-user tool
compare_opencode_runs.py    # Compare session costs
active_compute_time.py      # Report assistant message timing
zdrcompliant-model-search.sh # Search ZDR-compliant models
```

Each entrypoint supports `--help` and `--version` where applicable. See
[`docs/user-guide.md`](docs/user-guide.md) for full command details. The
deprecated `setup-global-model-choices.sh`,
`select-openrouter-models-optimized-for-cost.py`, and hidden
`recommend-models.py --save`/`--auto-select` aliases are scheduled for removal
in v3.0.0; see [CHANGELOG.md](CHANGELOG.md).

## Requirements and Limitations

- Bash, Python 3.10+, and Git; OpenCode CLI is optional but recommended for
  config validation. Snap requires Snapd.
- Offline/network limits, config validation fallback, backup behavior, and
  compatibility details are documented in the
  [User Guide](docs/user-guide.md), [Compatibility](docs/compatibility.md), and
  install guides.

## Documentation Map

- [Quickstart](docs/quickstart.md) — five-minute setup path
- [User Guide](docs/user-guide.md) — detailed workflows, scenarios, telemetry, recovery, troubleshooting
- [INSTALL_TARBALL.md](INSTALL_TARBALL.md) / [INSTALL_SNAP.md](INSTALL_SNAP.md) — installation and upgrades
- [docs/compatibility.md](docs/compatibility.md) — OpenCode version support
- [docs/commands.md](docs/commands.md) — command catalog, authoring, and extensibility
- [docs/agent-policy.md](docs/agent-policy.md) / [docs/engineering-practices.md](docs/engineering-practices.md) — policy and practices
- [guard-project.md](guard-project.md) — project guardrails reference
- [contributors.md](contributors.md) — contribution guide and protection checklist
- [docs/release-notes-2.2.0.md](docs/release-notes-2.2.0.md) — latest release notes
- [CHANGELOG.md](CHANGELOG.md) — change history
- [SPEC.md](SPEC.md) — technical specification (repository only)

## Troubleshooting

- **`command not found`:** for snap use `vibe-toolkit.setup-vibe`; for tar.gz
  ensure the toolkit `tools/` directory is on `PATH` and reload your shell.
- **OpenCode CLI not found:** setup works without it but skips configuration
  validation; install OpenCode to enable validation.
- More cases: [User Guide §Troubleshooting](docs/user-guide.md#9-troubleshooting)
  and the install guides.

## Links

- GitHub: https://github.com/samkamer/smk-vibe-tooling
- Issues: https://github.com/samkamer/smk-vibe-tooling/issues

## License

See the GitHub repository for license details.
