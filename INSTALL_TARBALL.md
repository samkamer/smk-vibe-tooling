# Installing Vibe Toolkit from tar.gz

This guide installs the toolkit from a GitHub Releases `tar.gz` archive, for
systems where you prefer not to (or cannot) use the Snap Store.

For the quick path after installation, see `docs/quickstart.md`; for full
workflows and reference material, see `docs/user-guide.md` (both are included
in this archive under `docs/` and live under `docs/` in the repository).

## Requirements

- Linux or macOS with `bash`
- `python3` 3.10 or newer
- `tar` and `curl` (or `wget`) for download/extraction
- `git` (optional, for some project setup features)
- OpenCode CLI (optional but recommended for config validation)
- Write access to the directory you extract into

Supported OpenCode versions are maintained in `docs/compatibility.md`. For
deeper prerequisites and environment details, see `docs/user-guide.md` and
`docs/compatibility.md` (under `docs/` in both the repository and this archive).

## Download

Download the archive and checksum from the GitHub releases page:

```bash
# Replace <version> with the release you want, e.g. 2.2.0
VERSION=2.2.0
BASE="https://github.com/samkamer/smk-vibe-tooling/releases/download/v${VERSION}"

curl -fLO "${BASE}/vibe-toolkit-${VERSION}.tar.gz"
curl -fLO "${BASE}/vibe-toolkit-${VERSION}.tar.gz.sha256"
```

Verify the checksum:

```bash
sha256sum -c "vibe-toolkit-${VERSION}.tar.gz.sha256"
```

## Extract

Extract into a stable user-local location. Using `--strip-components=1` places
the files directly under `~/.local/opt/vibe-toolkit` (so the `tools/` PATH stays
the same across upgrades):

```bash
mkdir -p ~/.local/opt/vibe-toolkit
tar xzf "vibe-toolkit-${VERSION}.tar.gz" -C ~/.local/opt/vibe-toolkit --strip-components=1
```

Resulting layout:

```
~/.local/opt/vibe-toolkit/
├── README.md
├── docs/
│   ├── quickstart.md
│   ├── user-guide.md
│   ├── compatibility.md
│   ├── commands.md
│   ├── release-notes-2.2.0.md
│   ├── release-notes-2.1.3.md
│   ├── release-notes-2.1.2.md
│   ├── release-notes-2.1.1.md
│   ├── release-notes-2.1.0.md
│   ├── release-notes-2.0.2.md
│   ├── release-notes-2.0.1.md
│   ├── release-notes-2.0.0.md
│   ├── CHANGELOG.md
│   ├── agent-policy.md
│   ├── engineering-practices.md
│   ├── guard-project.md
│   └── handoff.md resume.md handoff-auto.md resume-auto.md adopt-best-practices.md review-design.md review-code.md ux-review.md   (reference copies)
└── tools/
    ├── vibe
    ├── setup-vibe.sh
    ├── recommend-models.py
    ├── ... (all toolkit commands)
    ├── handoff.md resume.md handoff-auto.md resume-auto.md guard-project.md adopt-best-practices.md review-design.md review-code.md ux-review.md   (working templates)
    └── candidate_models.example.json
```

The 2.2.0 archive includes the additive `vibe` CLI launcher (`vibe --help`).
Use `vibe`; legacy commands are being removed during the v3.0.0 cleanup.

## Add `tools/` to your PATH

The toolkit requires all commands and templates to live in the same `tools/`
directory (they locate each other relative to their own path). Add that
directory to `PATH`, then reload your shell.

**bash**
```bash
echo 'export PATH="$PATH:$HOME/.local/opt/vibe-toolkit/tools"' >> ~/.bashrc
source ~/.bashrc
```

**zsh**
```bash
echo 'export PATH="$PATH:$HOME/.local/opt/vibe-toolkit/tools"' >> ~/.zshrc
source ~/.zshrc
```

**fish**
```bash
fish_add_path "$HOME/.local/opt/vibe-toolkit/tools"
```

To try it for the current shell only, without editing any file:

```bash
export PATH="$PATH:$HOME/.local/opt/vibe-toolkit/tools"
```

## Verify

```bash
setup-vibe.sh --help
recommend-models.py --help
setup-model-choices.sh --help
show-model-setup.py --help
guard-project.py --help
```

Then, from any project directory:

```bash
cd ~/my-project
git init            # if not already a repo
setup-vibe.sh --dry-run
```

Review the plan, then run `setup-vibe.sh` to apply.

## Upgrading

Re-download and re-extract over the same directory; the PATH entry does not
change:

```bash
VERSION=2.2.0
BASE="https://github.com/samkamer/smk-vibe-tooling/releases/download/v${VERSION}"
curl -fLO "${BASE}/vibe-toolkit-${VERSION}.tar.gz"
curl -fLO "${BASE}/vibe-toolkit-${VERSION}.tar.gz.sha256"
sha256sum -c "vibe-toolkit-${VERSION}.tar.gz.sha256"
tar xzf "vibe-toolkit-${VERSION}.tar.gz" -C ~/.local/opt/vibe-toolkit --strip-components=1
```

## Uninstalling

Remove the directory (and the PATH line you added):

```bash
rm -rf ~/.local/opt/vibe-toolkit
# then delete the matching export PATH line from ~/.bashrc / ~/.zshrc
```

Any configuration the toolkit installed into your projects (`.opencode/`,
`opencode.jsonc`, `.scratch/`, `docs/agent-policy.md`) is independent and must be
removed from each project separately.

## Troubleshooting

**`command not found`**
- Confirm `PATH` includes the `tools/` directory: `echo $PATH`
- Reload your shell: `source ~/.bashrc` (or `~/.zshrc`)
- Confirm the file is executable: `ls -l ~/.local/opt/vibe-toolkit/tools/setup-vibe.sh`

**Scripts fail to find sibling files**
- All commands and templates must stay together in `tools/`. Do not move individual
  scripts out of that directory or symlink them individually elsewhere.

**`python3` too old**
- Check `python3 --version`; the toolkit needs 3.10 or newer.

**OpenCode config validation skipped**
- If the OpenCode CLI is not installed, validation is skipped gracefully. Install
  OpenCode if you want the toolkit to validate its candidate configuration
  during setup (it uses `debug config --pure` on OpenCode v1 and `--standalone`
  on OpenCode v2).

**Other issues**
- Run any command with `--help` for usage.
- See the quick path: `docs/quickstart.md` and full guide: `docs/user-guide.md`.
- Report issues: https://github.com/samkamer/smk-vibe-tooling/issues
