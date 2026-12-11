#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
FILES=("handoff.md" "resume.md" "handoff-auto.md" "resume-auto.md" "guard-project.md" "adopt-best-practices.md")
DRY_RUN=0
ADD_EXCLUDE=0

usage() {
  cat <<'EOF'
Usage: setup-handoff.sh [OPTIONS]

Install handoff/resume slash commands into ./.opencode/commands/.

Options:
  -n, --dry-run   Show planned changes without modifying files
  --exclude       Add .opencode/ and .handoff.md to .git/info/exclude
  -h, --help      Show this help message
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    -n|--dry-run)
      DRY_RUN=1
      ;;
    --exclude)
      ADD_EXCLUDE=1
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 1
      ;;
  esac
  shift
done

for fname in "${FILES[@]}"; do
  if [ ! -r "$SCRIPT_DIR/$fname" ]; then
    echo "Error: missing template file: $SCRIPT_DIR/$fname" >&2
    exit 1
  fi
done

if [ "$ADD_EXCLUDE" -eq 1 ]; then
  if ! EXCLUDE_FILE="$(git rev-parse --git-path info/exclude 2>/dev/null)"; then
    echo "Error: --exclude requested, but current directory is not a Git repository." >&2
    exit 1
  fi
fi

CMD_DIR=".opencode/commands"
BACKUP_DIR="$CMD_DIR/backups"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"

next_backup_path() {
  local base="$1"
  local candidate="$BACKUP_DIR/${base}.${TIMESTAMP}.bak"
  local n=1
  while [ -e "$candidate" ]; do
    candidate="$BACKUP_DIR/${base}.${TIMESTAMP}.${n}.bak"
    n=$((n + 1))
  done
  printf '%s\n' "$candidate"
}

if [ "$DRY_RUN" -eq 1 ]; then
  echo "[dry-run] Target directory: $CMD_DIR"
  for fname in "${FILES[@]}"; do
    if [ -f "$CMD_DIR/$fname" ]; then
      echo "[dry-run] Backup: $CMD_DIR/$fname -> $(next_backup_path "$fname")"
    fi
    echo "[dry-run] Install: $SCRIPT_DIR/$fname -> $CMD_DIR/$fname (644)"
  done
  if [ "$ADD_EXCLUDE" -eq 1 ]; then
    echo "[dry-run] Ensure .opencode/ and .handoff.md in $EXCLUDE_FILE"
  fi
  exit 0
fi

for dir in ".opencode" "$CMD_DIR"; do
  if [ ! -d "$dir" ]; then
    mkdir -p "$dir"
    chmod 755 "$dir"
  fi
done

backed_up=0
for fname in "${FILES[@]}"; do
  if [ -f "$CMD_DIR/$fname" ]; then
    if [ ! -d "$BACKUP_DIR" ]; then
      mkdir -p "$BACKUP_DIR"
      chmod 700 "$BACKUP_DIR"
    fi
    backup_target="$(next_backup_path "$fname")"
    cp -p "$CMD_DIR/$fname" "$backup_target"
    echo "Backed up: $CMD_DIR/$fname -> $backup_target"
    backed_up=$((backed_up + 1))
  fi
done

if [ "$backed_up" -eq 0 ]; then
  echo "No existing project handoff/resume command files found; skipping backup."
fi

for fname in "${FILES[@]}"; do
  cp "$SCRIPT_DIR/$fname" "$CMD_DIR/$fname"
  chmod 644 "$CMD_DIR/$fname"
done

if [ "$ADD_EXCLUDE" -eq 1 ]; then
  mkdir -p "$(dirname "$EXCLUDE_FILE")"
  touch "$EXCLUDE_FILE"
  for pattern in '.opencode/' '.handoff.md'; do
    if ! grep -qxF "$pattern" "$EXCLUDE_FILE"; then
      printf '%s\n' "$pattern" >> "$EXCLUDE_FILE"
      echo "Added to $EXCLUDE_FILE: $pattern"
    fi
  done
fi

ls -la "$CMD_DIR"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git status -s
fi
