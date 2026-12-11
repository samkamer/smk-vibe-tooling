# Next Session Plan: tar.gz Distribution + Dual Install Docs

## Goal
Ship a GitHub Releases tar.gz distribution alongside the existing snap, with
separate install docs for each channel. No changes to existing tool code are
required (verified in the prior planning session).

## Decisions (locked)
- tar.gz layout = `vibe-toolkit-<version>/` with `docs/` + `tools/`.
- `tools/` holds ALL scripts AND the 4 working templates (handoff, resume,
  handoff-auto, resume-auto) so `SCRIPT_DIR`/`TOOLKIT_DIR` resolve unchanged.
- `tools/` also includes `candidate_models.example.json`.
- `docs/` holds `INSTALL_TARBALL.md`, the getting-started guide, `guard-project.md`,
  and reference copies of the command templates.
- EXCLUDE from tar.gz: `tests/`, `.scratch/`, `.git/`, `.github/`,
  `snapcraft.yaml`, `SPEC.md`, `INSTALL_SNAP.md`, `enhancement.md`, `fixplan.md`.
- Root `README.md` becomes a distribution-agnostic choice page.
- `INSTALL_SNAP.md` lives in the repo only (NOT in tar.gz).
- `INSTALL_TARBALL.md` lives in the repo AND `docs/` (in tar.gz).
- Version source of truth = git tag. Bump to **v1.0.1** (do NOT re-tag v1.0.0).
- Extraction target = `~/.local/opt/vibe-toolkit/` via `--strip-components=1`
  (stable `tools/` PATH across upgrades).
- Release notes include copy-paste install + PATH commands (bash/zsh/fish).
- Doc depth = minimal + troubleshooting; deep prerequisites live in the guide.
- Optional `--version` flag on tools = low priority, may defer.

## Files created in this planning session
1. `INSTALL_TARBALL.md` (repo root)
2. `INSTALL_SNAP.md` (repo root)
3. `.github/workflows/release.yml`
4. `nextsessionplan.md` (this file)

## Files modified in this planning session
1. `README.md` (root) — choice page
2. `SPEC.md` — §22 Distribution & Release
3. `enhancement.md` — "tar.gz distribution" entry (task record)

## Remaining execution work (next session)
1. Confirm the new files are correct; run `bash -n` / a YAML lint if available.
2. Commit the changes (only on explicit user request).
3. Tag and release:
   - `git tag v1.0.1` (new tag; leave v1.0.0 intact)
   - `git push origin v1.0.1` → triggers `.github/workflows/release.yml`
   - Watch the Actions run; confirm the release asset + sha256 publish.

## Verification (Q6: portability) — after release
1. Download `vibe-toolkit-1.0.1.tar.gz` + `.sha256` into `.scratch/tmp/`.
2. `sha256sum -c` passes.
3. Extract with `--strip-components=1` into a scratch dir (do NOT touch real
   `~/.local/opt` during verification without approval).
4. Assert structure:
   - `docs/` has INSTALL_TARBALL.md + guide; NO SPEC/INSTALL_SNAP/enhancement/fixplan.
   - `tools/` has 12 scripts + command templates + `candidate_models.example.json`.
   - No `tests/`, `.scratch/`, `.git/`, `.github/`, `snapcraft.yaml`.
5. `export PATH="$EXTRACT_DIR/tools:$PATH"`.
6. From at least 3 dirs (`~`, `.scratch/tmp`, a fresh `git init` project):
   `setup-vibe.sh --help`, `recommend-models.py --help`, `guard-project.py --help`,
   and `setup-vibe.sh --dry-run` in the temp project → exit 0, no errors.
7. Confirm no absolute-path breakage from running outside the extracted dir.

## Handoff
- Update `.handoff.md`: tar.gz v1.0.1 published; docs split; version = git tag.

## Guardrails
- Work only inside the workspace + `.scratch/`. Do not write to `~/.local` or the
  real config without explicit approval; verify in `.scratch/tmp/` first.
- No secrets; do not weaken permissions; do not push unrelated commits.
- Commit/push/tag only on explicit user request.

## Done when
- Release v1.0.1 published with tar.gz + sha256.
- Extracted archive passes structure + portability checks from multiple dirs.
- `README.md`, `INSTALL_TARBALL.md`, `INSTALL_SNAP.md` present; `SPEC.md` §22 added;
  `enhancement.md` entry added; tests still 89 green.
