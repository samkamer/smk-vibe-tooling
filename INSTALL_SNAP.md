# Installing Vibe Toolkit from the Snap Store

This guide installs and sets up the toolkit as a snap. For systems where snap is
not available, use the [tar.gz install guide](INSTALL_TARBALL.md) instead.

For the quick path after installation, see
[`docs/quickstart.md`](docs/quickstart.md); for full workflows and reference
material, see [`docs/user-guide.md`](docs/user-guide.md). Toolkit 2.x supports
OpenCode v1.19.6+ and OpenCode v2; see
[`docs/compatibility.md`](docs/compatibility.md) for the compatibility matrix.

## Requirements

- Ubuntu 20.04+ (or a Linux distribution with snap installed)
- `snapd` running
- OpenCode CLI (optional but recommended)

## Install

```bash
snap install vibe-toolkit
```

Snap namespaces every command under the snap name. Commands are run as
`vibe-toolkit.<command>`.

## One-time snap connections (strict confinement)

Strict confinement cannot see hidden directories such as `~/.local` or
`~/.config` through the `home` interface. To let the toolkit read the live
OpenCode database, read/write the OpenCode config, and read the TUI model
state, connect the `personal-files` plugs **once** after installing:

```bash
sudo snap connect vibe-toolkit:opencode-data
sudo snap connect vibe-toolkit:opencode-config
sudo snap connect vibe-toolkit:opencode-state
```

- `opencode-data` grants access to `~/.local/share/opencode` (session DB).
- `opencode-config` grants access to `~/.config/opencode` (global config).
- `opencode-state` grants read access to `~/.local/state/opencode` (TUI model
  state, used by `show-model-setup --state`).

Connections persist across `snap refresh` and normal command runs. Re-run the
connections only after `snap remove vibe-toolkit` and a fresh install.

Without the connections, `recommend-models` falls back to catalog-only pricing
(it cannot read session history), and global setup cannot write
`~/.config/opencode`. The [tar.gz install guide](INSTALL_TARBALL.md) avoids this
step entirely because it runs under your own user permissions.

## Quick Start

Always preview first, then apply:

```bash
# From your project directory
cd ~/my-project
git init            # if not already a repo

vibe-toolkit.setup-vibe --dry-run
vibe-toolkit.setup-vibe
```

## Available Commands

```bash
vibe-toolkit.setup-vibe               # One-command greenfield setup
vibe-toolkit.recommend-models         # Model selection and cost analysis
vibe-toolkit.setup-model-choices      # Install model choices (project-local by default)
vibe-toolkit.show-model-setup         # Show global/local/effective model config
vibe-toolkit.guard-project            # Project guardrails setup
vibe-toolkit.compare-opencode-runs    # Compare session costs
vibe-toolkit.active-compute-time      # Report assistant message timing
vibe-toolkit.zdrcompliant-model-search# Search ZDR-compliant models
```

Each command supports `--help`:

```bash
vibe-toolkit.setup-vibe --help
```

## Where the Documentation Lives

Snap bundles the docs inside the snap instead of your working directory. Read them
from:

```bash
ls /snap/vibe-toolkit/current/share/doc/

cat /snap/vibe-toolkit/current/share/doc/quickstart.md
cat /snap/vibe-toolkit/current/share/doc/user-guide.md
cat /snap/vibe-toolkit/current/share/doc/compatibility.md
cat /snap/vibe-toolkit/current/share/doc/commands.md
cat /snap/vibe-toolkit/current/share/doc/guard-project.md
```

## Configuration

- **Local setup (default):** writes to `.opencode/` in the current project.
- **Global setup:** `--global-models --global-commands` writes to
  `~/.config/opencode/`.

```bash
vibe-toolkit.setup-vibe --global-models --global-commands
```

## Verify

```bash
vibe-toolkit.setup-vibe --help
```

## Upgrading

```bash
snap refresh vibe-toolkit
```

## Uninstalling

```bash
snap remove vibe-toolkit
```

Project-level configuration (`.opencode/`, `opencode.jsonc`, `.scratch/`,
`docs/agent-policy.md`) is independent and must be removed from each project
separately.

## Troubleshooting

**`command not found`**
- Use the full snap name: `vibe-toolkit.setup-vibe`, not `setup-vibe`.

**`opencode CLI not found`**
- The toolkit works without OpenCode but skips config validation. Install it if
  you want validation: `snap install opencode`.

**Snap confinement / permission errors**
- The snap uses strict confinement with `home`, `network`, and a read-only
  `/usr/bin` plug. Hidden paths under `~/.local`, `~/.local/state`, and
  `~/.config` need the one-time `personal-files` connections described in
  [One-time snap connections](#one-time-snap-connections-strict-confinement).
  For other paths outside these, prefer the
  [tar.gz install guide](INSTALL_TARBALL.md), which runs under your own user
  permissions.

**More help**
- `vibe-toolkit.setup-vibe --help`
- Report issues: https://github.com/samkamer/smk-vibe-tooling/issues
