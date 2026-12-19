#!/usr/bin/env bash
# Build the primary tar.gz distribution.
# Usage: scripts/build_release_tarball.sh <version> [output-dir]
set -euo pipefail

VERSION="${1:?usage: $0 <version> [output-dir]}"
OUT_DIR="${2:-dist}"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
STAGE="vibe-toolkit-${VERSION}"
BUILD="${OUT_DIR}/${STAGE}"

rm -rf "$BUILD"
mkdir -p "${BUILD}/docs" "${BUILD}/tools"

# All commands + shared modules go in tools/ so SCRIPT_DIR/TOOLKIT_DIR resolve.
cp "${ROOT}"/*.sh "${ROOT}"/*.py "${BUILD}/tools/"
cp -R "${ROOT}/vibe_toolkit" "${BUILD}/tools/vibe_toolkit"
cp "${ROOT}/VERSION" "${BUILD}/tools/"
# Working copies of the command templates (installers read them from SCRIPT_DIR).
COMMAND_TEMPLATES=(handoff.md resume.md handoff-auto.md resume-auto.md guard-project.md adopt-best-practices.md review-design.md review-code.md ux-review.md analyse-requirements.md build-user-stories.md build-project-plan.md build-design.md)
for template in "${COMMAND_TEMPLATES[@]}"; do
  cp "${ROOT}/${template}" "${BUILD}/tools/"
done
# Example candidate file for reference.
cp "${ROOT}/candidate_models.example.json" "${BUILD}/tools/"

# User-facing docs bundled in the archive.
cp "${ROOT}/INSTALL_TARBALL.md" "${ROOT}/docs/quickstart.md" "${ROOT}/docs/user-guide.md" "${ROOT}/guard-project.md" "${ROOT}/docs/agent-policy.md" "${ROOT}/docs/engineering-practices.md" "${ROOT}/docs/compatibility.md" "${ROOT}/docs/commands.md" "${ROOT}/docs/release-notes-2.0.0.md" "${ROOT}/docs/release-notes-2.0.1.md" "${ROOT}/docs/release-notes-2.0.2.md" "${ROOT}/docs/release-notes-2.1.0.md" "${BUILD}/docs/"
# Reference copies of the templates alongside the docs.
for template in "${COMMAND_TEMPLATES[@]}"; do
  if [ "$template" != "guard-project.md" ]; then
    cp "${ROOT}/${template}" "${BUILD}/docs/"
  fi
done

# Root README (choice page).
cp "${ROOT}/README.md" "${BUILD}/README.md"

chmod +x "${BUILD}/tools/"*.sh "${BUILD}/tools/"*.py

tar -C "$OUT_DIR" -czf "${OUT_DIR}/${STAGE}.tar.gz" "$STAGE"
( cd "$OUT_DIR" && sha256sum "${STAGE}.tar.gz" > "${STAGE}.tar.gz.sha256" )

printf 'Built %s\n' "${OUT_DIR}/${STAGE}.tar.gz"
printf 'Built %s\n' "${OUT_DIR}/${STAGE}.tar.gz.sha256"
