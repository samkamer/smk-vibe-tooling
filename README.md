# Vibe Toolkit for OpenCode

One-command setup for the OpenCode AI coding toolkit with automatic model selection, guardrails, and slash commands.

## Quick Start

```bash
# Install from Snap Store
snap install vibe-toolkit

# Run setup (dry-run first)
vibe-toolkit.setup-vibe --dry-run

# Apply changes
vibe-toolkit.setup-vibe
```

## Documentation

### Getting Started (Read This First)
```bash
# View full user guide
cat /snap/vibe-toolkit/current/share/doc/opencode_toolkit_getting_started_guide.md

# Or use command help
vibe-toolkit.setup-vibe --help
```

### Available Documentation in Snap
All documentation is bundled in: `/snap/vibe-toolkit/current/share/doc/`

**Key files:**
- `opencode_toolkit_getting_started_guide.md` - Complete user guide with workflows
- `SPEC.md` - Technical specification and design decisions
- `handoff.md` - Session checkpoint templates
- `guard-project.md` - Project guardrails documentation

### View Documentation
```bash
# List all docs
ls /snap/vibe-toolkit/current/share/doc/

# Read the main guide
cat /snap/vibe-toolkit/current/share/doc/opencode_toolkit_getting_started_guide.md

# Search for topics
grep -r "dry-run" /snap/vibe-toolkit/current/share/doc/
```

## Available Commands

```bash
vibe-toolkit.setup-vibe              # Main: One-command greenfield setup
vibe-toolkit.recommend-models        # Model selection and cost analysis
vibe-toolkit.guard-project           # Project guardrails setup
vibe-toolkit.compare-opencode-runs   # Compare session costs
vibe-toolkit.active-compute-time     # Report assistant message timing
vibe-toolkit.zdrcompliant-model-search # Search ZDR-compliant models
```

Each command includes help:
```bash
vibe-toolkit.setup-vibe --help
vibe-toolkit.recommend-models --help
```

## Requirements

- **Git** - Project version control
- **OpenCode** - Main AI coding toolkit (optional, but recommended)
  ```bash
  snap install opencode
  # or install via GitHub
  ```
- **Ubuntu/Linux** - Snap Store support (20.04+)

## Scenarios

### New Project (Greenfield)
```bash
mkdir my-project && cd my-project
git init
vibe-toolkit.setup-vibe
```

### Existing Project
```bash
cd existing-project
vibe-toolkit.setup-vibe --global-models
```

### Dry-run (No Changes)
```bash
cd my-project
vibe-toolkit.setup-vibe --dry-run
# View the plan, then run without --dry-run to apply
```

## Configuration

### Global Setup
```bash
vibe-toolkit.setup-vibe --global-models --global-commands
# Installs to ~/.config/opencode/ and ~/.local/bin/
```

### Local Setup (Default)
```bash
vibe-toolkit.setup-vibe
# Installs to .opencode/ in your project
```

## Features

✅ **Automatic Model Selection**
- Analyzes recent OpenCode sessions
- Recommends frontier/cheap model tiers
- Provides cost estimates

✅ **Project Guardrails**
- Creates `.scratch/` directory structure
- Sets up `.opencode/` command templates
- Configures per-project settings

✅ **Slash Commands**
- `handoff` - Checkpoint session context
- `resume` - Continue from checkpoint
- `guard-project` - Setup guardrails

✅ **Cost Analysis**
- Compare model costs across sessions
- Track active compute time
- Find ZDR-compliant models

## Troubleshooting

### "Command not found"
```bash
# Wrong
setup-vibe --help

# Correct (use full snap name)
vibe-toolkit.setup-vibe --help
```

### "opencode CLI not found"
This is OK - the toolkit gracefully handles it. Install OpenCode if you want validation:
```bash
snap install opencode
```

### Need More Help
1. Check the full guide: `cat /snap/vibe-toolkit/current/share/doc/opencode_toolkit_getting_started_guide.md`
2. Run command with `--help`: `vibe-toolkit.setup-vibe --help`
3. Check GitHub: https://github.com/samkamer/smk-vibe-tooling

## GitHub Repository

Full source, issues, and latest documentation:
https://github.com/samkamer/smk-vibe-tooling

## Snap Store

https://snapcraft.io/vibe-toolkit

## License

See GitHub repository for license details.
