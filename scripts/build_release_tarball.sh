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
cp "${ROOT}/handoff.md" "${ROOT}/resume.md" "${ROOT}/handoff-auto.md" "${ROOT}/resume-auto.md" "${ROOT}/guard-project.md" "${ROOT}/adopt-best-practices.md" "${BUILD}/tools/"
# Example candidate file for reference.
cp "${ROOT}/candidate_models.example.json" "${BUILD}/tools/"

# User-facing docs bundled in the archive.
cp "${ROOT}/INSTALL_TARBALL.md" "${ROOT}/opencode_toolkit_getting_started_guide.md" "${ROOT}/guard-project.md" "${ROOT}/docs/engineering-practices.md" "${ROOT}/docs/compatibility.md" "${BUILD}/docs/"
# Reference copies of the templates alongside the docs.
cp "${ROOT}/handoff.md" "${ROOT}/resume.md" "${ROOT}/handoff-auto.md" "${ROOT}/resume-auto.md" "${ROOT}/adopt-best-practices.md" "${BUILD}/docs/"

# Root README (choice page).
cp "${ROOT}/README.md" "${BUILD}/README.md"

chmod +x "${BUILD}/tools/"*.sh "${BUILD}/tools/"*.py

tar -C "$OUT_DIR" -czf "${OUT_DIR}/${STAGE}.tar.gz" "$STAGE"
( cd "$OUT_DIR" && sha256sum "${STAGE}.tar.gz" > "${STAGE}.tar.gz.sha256" )

printf 'Built %s\n' "${OUT_DIR}/${STAGE}.tar.gz"
printf 'Built %s\n' "${OUT_DIR}/${STAGE}.tar.gz.sha256"
