#!/usr/bin/env bash
# Build the primary tar.gz distribution.
# Usage: scripts/build_release_tarball.sh <version> [output-dir]
set -euo pipefail

VERSION="${1:?usage: $0 <version> [output-dir]}"
if ! [[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z][0-9A-Za-z.-]*)?$ ]]; then
  echo "Error: invalid version '$VERSION'; expected X.Y.Z or X.Y.Z-prerelease." >&2
  exit 1
fi
OUT_DIR="${2:-dist}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
STAGE="vibe-toolkit-${VERSION}"
BUILD="${OUT_DIR}/${STAGE}"

rm -rf "$BUILD"
mkdir -p "${BUILD}/docs" "${BUILD}/tools/vibe_toolkit"

# Explicit release allowlists: only these files enter the tarball. Keep dev
# artifacts (__pycache__, *.pyc, untracked scratch files) out by construction.
COMMAND_SCRIPTS=(
  active_compute_time.py
  compare_opencode_runs.py
  global-handoff-setup.sh
  guard-project.py
  recommend-models.py
  select-openrouter-models-optimized-for-cost.py
  setup-commands.sh
  setup-global-model-choices.sh
  setup-handoff.sh
  setup-model-choices.sh
  setup-vibe.sh
  show-model-setup.py
  toolkit_version.py
  vibe
  zdrcompliant-model-search.sh
)
INTERNAL_MODULES=(
  opencode_config.py
  opencode_sessions.py
)
PACKAGE_MODULES=(
  __init__.py
  catalogs.py
  cli.py
  commands.py
  config_io.py
  fsutil.py
  guard.py
  handoff.py
  model_choices.py
  models.py
  search.py
  sessions.py
  setup.py
  version.py
  wiki.py
  wiki_checks.py
)
COMMAND_TEMPLATES=(
  handoff.md
  resume.md
  handoff-auto.md
  resume-auto.md
  guard-project.md
  adopt-best-practices.md
  review-design.md
  review-code.md
  ux-review.md
  analyse-requirements.md
  build-user-stories.md
  build-project-plan.md
  build-design.md
)
DOC_FILES=(
  INSTALL_TARBALL.md
  docs/quickstart.md
  docs/user-guide.md
  docs/agent-policy.md
  docs/engineering-practices.md
  docs/compatibility.md
  docs/commands.md
  CHANGELOG.md
)
DATA_FILES=(
  VERSION
  candidate_models.example.json
)

copy_required() {
  local src="$1"
  local dest="$2"
  if [ -L "$src" ]; then
    echo "Error: release input must not be a symlink: $src" >&2
    exit 1
  fi
  if [ ! -f "$src" ]; then
    echo "Error: required release file missing: $src" >&2
    exit 1
  fi
  cp "$src" "$dest"
  chmod 644 "$dest"
}

# Commands + internal compatibility modules go in tools/ so SCRIPT_DIR resolves.
for script in "${COMMAND_SCRIPTS[@]}"; do
  copy_required "${ROOT}/${script}" "${BUILD}/tools/${script}"
  chmod 755 "${BUILD}/tools/${script}"
done
for module in "${INTERNAL_MODULES[@]}"; do
  copy_required "${ROOT}/${module}" "${BUILD}/tools/${module}"
done

# Shared package modules (explicit list; never copy __pycache__ or stray files).
for module in "${PACKAGE_MODULES[@]}"; do
  copy_required "${ROOT}/vibe_toolkit/${module}" "${BUILD}/tools/vibe_toolkit/${module}"
done

# Working copies of command templates (installers read them from SCRIPT_DIR).
for template in "${COMMAND_TEMPLATES[@]}"; do
  copy_required "${ROOT}/${template}" "${BUILD}/tools/${template}"
  copy_required "${ROOT}/${template}" "${BUILD}/docs/${template}"
done

# Data files used by the toolkit.
for data in "${DATA_FILES[@]}"; do
  copy_required "${ROOT}/${data}" "${BUILD}/tools/$(basename "${data}")"
done

# User-facing docs bundled in the archive.
for doc in "${DOC_FILES[@]}"; do
  copy_required "${ROOT}/${doc}" "${BUILD}/docs/$(basename "${doc}")"
done

# Include every release-notes file systematically (no hardcoded release list).
shopt -s nullglob
RELEASE_NOTES=("${ROOT}"/docs/release-notes-*.md)
if [ "${#RELEASE_NOTES[@]}" -eq 0 ]; then
  echo "Error: no release notes found in docs/" >&2
  exit 1
fi
for note in "${RELEASE_NOTES[@]}"; do
  note_name="$(basename "${note}")"
  if [[ ! "$note_name" =~ ^release-notes-[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z][0-9A-Za-z.-]*)?\.md$ ]]; then
    echo "Error: invalid release notes filename: docs/${note_name} (expected release-notes-X.Y.Z.md)" >&2
    exit 1
  fi
done
for note in "${RELEASE_NOTES[@]}"; do
  copy_required "${note}" "${BUILD}/docs/$(basename "${note}")"
done

# Archive-specific README: rewrite relocated doc links and repository-only links.
python3 "${ROOT}/scripts/render_archive_readme.py" \
  "${ROOT}/README.md" "${BUILD}/README.md"
chmod 644 "${BUILD}/README.md"

tar -C "$OUT_DIR" -czf "${OUT_DIR}/${STAGE}.tar.gz" "$STAGE"
( cd "$OUT_DIR" && sha256sum "${STAGE}.tar.gz" > "${STAGE}.tar.gz.sha256" )

printf 'Built %s\n' "${OUT_DIR}/${STAGE}.tar.gz"
printf 'Built %s\n' "${OUT_DIR}/${STAGE}.tar.gz.sha256"
