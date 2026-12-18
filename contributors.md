# Contributors

## Maintainers

- **Samir Kamerkar** — <samir.kamerkar@canonical.com>

## Repository protection checklist (manual)

These GitHub repository settings are manual and are not enforced by repository
code or the toolkit gate. Maintainers must keep them enabled:

- Protect `main` and `release/1.x`: require PR review and passing CI checks
  (`pytest (py3.10)`, `pytest (py3.12)`, `static`, `secret-scan`, `package`,
  `opencode-compat`, `dependency-review` on PRs), require linear history, and
  block force-push and deletion.
- Require CODEOWNERS review for the sensitive paths listed in
  [`.github/CODEOWNERS`](.github/CODEOWNERS): guard/permission policy, command
  catalog/installer, CI/release workflows, release build script, packaging, and
  agent policy.
- Protect release tags matching `v*`; require human release approval before
  tagging/publishing and verify `VERSION`, `snapcraft.yaml`, and
  `docs/release-notes-<version>.md` match the tag.

## Contributing

Contributions are welcome. Before opening a pull request:

- Read the workflow guide: [`opencode_toolkit_getting_started_guide.md`](opencode_toolkit_getting_started_guide.md).
- For v2 architecture, layering, and the hard contract, read
  [`docs/v2-architecture-review.md`](docs/v2-architecture-review.md).
- Run the offline test suite and syntax checks:

  ```bash
  python3 -m pytest -q
  bash -n ./*.sh
  python3 -m py_compile ./*.py vibe_toolkit/*.py
  ```

- Keep user-facing docs (`README.md`, install guides, and the getting-started
  guide) in sync with behavior changes, and add an entry to
  [`CHANGELOG.md`](CHANGELOG.md) for notable changes.
- Backports to `release/1.x` are limited to security, correctness, data-loss,
  and OpenCode-v1 compatibility fixes; do not backport the v2 package,
  layering changes, or architecture work.
- Use conventional commit messages (for example
  `fix(guard): ...`, `docs(v2): ...`, or `feat(v2): ...`).

## Reporting issues

Report bugs and feature requests at
<https://github.com/samkamer/smk-vibe-tooling/issues>.
