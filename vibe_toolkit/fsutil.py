"""Backups, safe writes, and atomic replace."""

from __future__ import annotations

import os
import shutil
import tempfile
from datetime import datetime
from pathlib import Path


def timestamp_now() -> str:
    """Return a filesystem-safe local timestamp."""
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def default_file_mode() -> int:
    """Return the mode a newly created regular file gets under the current umask."""
    current = os.umask(0)
    os.umask(current)
    return 0o666 & ~current


def next_backup_path(
    target: Path,
    *,
    timestamp: str | None = None,
    backup_dir: Path | None = None,
) -> Path:
    """Return the next unused backup path for ``target``."""
    ts = timestamp or timestamp_now()
    directory = backup_dir if backup_dir is not None else target.parent / "backups"
    candidate = directory / f"{target.name}.{ts}.bak"
    n = 1
    while candidate.exists():
        candidate = directory / f"{target.name}.{ts}.{n}.bak"
        n += 1
    return candidate


def backup_file(
    target: Path,
    *,
    timestamp: str | None = None,
    backup_dir: Path | None = None,
    mode: int | None = None,
) -> Path:
    """Copy an existing file to its next backup path and return that path."""
    if not target.is_file():
        raise FileNotFoundError(target)
    backup = next_backup_path(target, timestamp=timestamp, backup_dir=backup_dir)
    backup.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, backup)
    if mode is not None:
        backup.chmod(mode)
    return backup


def atomic_write_bytes(path: Path, content: bytes, *, mode: int = 0o644) -> None:
    """Atomically replace ``path`` with ``content`` using a same-directory temp file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent
    )
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_text(
    path: Path, content: str, *, mode: int = 0o644, encoding: str = "utf-8"
) -> None:
    """Atomically replace ``path`` with UTF-8 text content."""
    atomic_write_bytes(path, content.encode(encoding), mode=mode)
