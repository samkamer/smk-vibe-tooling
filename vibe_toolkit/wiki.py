"""Project-wiki canonical formats, restricted metadata parser, and scaffold (L0)."""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from .fsutil import atomic_write_text, backup_file, next_backup_path, timestamp_now

WIKI_GROUPS: tuple[str, ...] = (
    "requirements",
    "user-stories",
    "project-plan",
    "architecture-design",
)
WIKI_STATUSES: tuple[str, ...] = ("draft", "approved", "stale", "superseded")
WIKI_LINK_TYPES: tuple[str, ...] = (
    "Upstream",
    "Downstream",
    "Supersedes",
    "Superseded by",
    "Sources",
)
METADATA_KEYS: tuple[str, ...] = (
    "id",
    "type",
    "title",
    "status",
    "created",
    "updated",
    "provenance",
    "approval",
    "supersedes",
)
PROVENANCE_KEYS: tuple[str, ...] = ("command", "base", "dirty")
APPROVAL_KEYS: tuple[str, ...] = (
    "required",
    "approved_by",
    "approved_at",
    "evidence",
)

_ID_RE = re.compile(r"^(?:REQ|US|MS|ITER|DESIGN|ADR)-\d{3,}$")
_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_FORBIDDEN_SCALAR_START = set("{[&*!|>@`%")
_UNQUOTED_SAFE_RE = re.compile(r"^[A-Za-z0-9_./<>()@:+-][A-Za-z0-9_./<>()@:+-]*(?: [A-Za-z0-9_./<>()@:+-]+)*$")


class WikiFormatError(ValueError):
    """Raised when wiki metadata or Markdown format is not canonical."""


class WikiScaffoldError(RuntimeError):
    """Raised when wiki scaffold paths conflict."""


@dataclass(frozen=True)
class IndexRow:
    id: str
    title: str
    group: str
    status: str
    link_path: str


@dataclass(frozen=True)
class WikiLink:
    kind: str
    label: str
    path: str

    @property
    def target_id(self) -> str:
        return Path(self.path).stem


@dataclass
class WikiScaffoldReport:
    wiki_root: Path
    created_dirs: list[Path] = field(default_factory=list)
    created: list[Path] = field(default_factory=list)
    updated: list[Path] = field(default_factory=list)
    unchanged: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    backed_up: list[tuple[Path, Path]] = field(default_factory=list)


def is_valid_wiki_id(value: str) -> bool:
    return bool(_ID_RE.fullmatch(value))


def _strip_inline_comment(raw: str) -> str:
    quote: str | None = None
    escaped = False
    result: list[str] = []
    for index, char in enumerate(raw):
        if escaped:
            result.append(char)
            escaped = False
            continue
        if quote == '"' and char == "\\":
            result.append(char)
            escaped = True
            continue
        if char in ("'", '"'):
            if quote is None:
                quote = char
            elif quote == char:
                quote = None
            result.append(char)
            continue
        if char == "#" and quote is None and (index == 0 or raw[index - 1].isspace()):
            break
        result.append(char)
    return "".join(result).rstrip()


def _parse_scalar(raw: str, location: str) -> Any:
    value = raw.strip()
    if not value:
        raise WikiFormatError(f"{location}: empty value")
    if value[0] == '"':
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise WikiFormatError(f"{location}: invalid quoted string") from exc
        if not isinstance(parsed, str):
            raise WikiFormatError(f"{location}: expected string")
        return parsed
    if value[0] == "'":
        if len(value) < 2 or value[-1] != "'":
            raise WikiFormatError(f"{location}: unterminated single-quoted string")
        inner = value[1:-1]
        if "'" in inner.replace("''", ""):
            raise WikiFormatError(f"{location}: invalid single-quoted string")
        return inner.replace("''", "'")
    if value == "null":
        return None
    if value == "true":
        return True
    if value == "false":
        return False
    if value[0] in _FORBIDDEN_SCALAR_START:
        raise WikiFormatError(f"{location}: unsupported YAML scalar syntax")
    if value in ("~", "yes", "no", "on", "off", "True", "False", "NULL"):
        raise WikiFormatError(f"{location}: non-canonical scalar {value!r}")
    return value


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Parse canonical restricted YAML front matter and return (metadata, body)."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\r\n") != "---":
        raise WikiFormatError("front matter must start with ---")
    close_index = None
    for index in range(1, len(lines)):
        if lines[index].rstrip("\r\n") == "---":
            close_index = index
            break
    if close_index is None:
        raise WikiFormatError("front matter missing closing ---")
    front_lines = [line.rstrip("\r\n") for line in lines[1:close_index]]
    body = "".join(lines[close_index + 1 :])
    metadata: dict[str, Any] = {}
    current_map_key: str | None = None
    current_map: dict[str, Any] | None = None

    for line_number, line in enumerate(front_lines, start=2):
        if "\t" in line:
            raise WikiFormatError(f"line {line_number}: tabs are not allowed")
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        leading = line[: len(line) - len(line.lstrip(" \t"))]
        indent = len(leading)
        content = _strip_inline_comment(line[indent:])
        if not content:
            continue
        if ":" not in content:
            raise WikiFormatError(f"line {line_number}: expected key: value")
        key, raw_value = content.split(":", 1)
        key = key.strip()
        raw_value = raw_value.strip()
        if not _KEY_RE.fullmatch(key):
            raise WikiFormatError(f"line {line_number}: invalid key {key!r}")

        if indent == 0:
            current_map_key = None
            current_map = None
            if key in metadata:
                raise WikiFormatError(f"line {line_number}: duplicate key {key!r}")
            if raw_value == "":
                nested: dict[str, Any] = {}
                metadata[key] = nested
                current_map_key = key
                current_map = nested
            else:
                metadata[key] = _parse_scalar(raw_value, f"line {line_number} key {key}")
        elif indent == 2:
            if current_map is None or current_map_key is None:
                raise WikiFormatError(f"line {line_number}: unexpected indentation")
            if raw_value == "":
                raise WikiFormatError(f"line {line_number}: nested maps allow one level only")
            if key in current_map:
                raise WikiFormatError(f"line {line_number}: duplicate key {key!r}")
            current_map[key] = _parse_scalar(
                raw_value, f"line {line_number} key {current_map_key}.{key}"
            )
        else:
            raise WikiFormatError(f"line {line_number}: invalid indentation")

    for key, value in metadata.items():
        if isinstance(value, dict) and not value:
            raise WikiFormatError(f"empty nested map not allowed for {key!r}")
    return metadata, body


def validate_page_metadata(metadata: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the fixed wiki page metadata schema and return a plain dict."""
    if not isinstance(metadata, Mapping):
        raise WikiFormatError("metadata must be a mapping")
    keys = tuple(metadata.keys())
    if set(keys) != set(METADATA_KEYS):
        missing = sorted(set(METADATA_KEYS) - set(keys))
        extra = sorted(set(keys) - set(METADATA_KEYS))
        detail = []
        if missing:
            detail.append(f"missing {missing}")
        if extra:
            detail.append(f"unexpected {extra}")
        raise WikiFormatError("invalid metadata keys: " + ", ".join(detail))

    result = dict(metadata)
    page_id = result["id"]
    if not isinstance(page_id, str) or not is_valid_wiki_id(page_id):
        raise WikiFormatError("id must be a valid stable wiki ID")
    for field_name in ("type", "title", "created", "updated"):
        value = result[field_name]
        if not isinstance(value, str) or not value.strip():
            raise WikiFormatError(f"{field_name} must be a non-empty string")
    status = result["status"]
    if status not in WIKI_STATUSES:
        raise WikiFormatError(f"invalid status: {status!r}")

    provenance = result["provenance"]
    if not isinstance(provenance, Mapping) or set(provenance.keys()) != set(
        PROVENANCE_KEYS
    ):
        raise WikiFormatError("provenance must contain command, base, dirty")
    if not isinstance(provenance["command"], str) or not provenance["command"].strip():
        raise WikiFormatError("provenance.command must be a non-empty string")
    base = provenance["base"]
    if base is not None and not isinstance(base, str):
        raise WikiFormatError("provenance.base must be a commit string or null")
    if not isinstance(provenance["dirty"], bool):
        raise WikiFormatError("provenance.dirty must be a boolean")

    approval = result["approval"]
    if not isinstance(approval, Mapping) or set(approval.keys()) != set(APPROVAL_KEYS):
        raise WikiFormatError("approval must contain required, approved_by, approved_at, evidence")
    if not isinstance(approval["required"], bool):
        raise WikiFormatError("approval.required must be a boolean")
    for field_name in ("approved_by", "approved_at", "evidence"):
        value = approval[field_name]
        if value is not None and not isinstance(value, str):
            raise WikiFormatError(f"approval.{field_name} must be a string or null")
    supersedes = result["supersedes"]
    if supersedes is not None and (
        not isinstance(supersedes, str) or not is_valid_wiki_id(supersedes)
    ):
        raise WikiFormatError("supersedes must be a wiki ID or null")
    return result


def _format_scalar(value: Any, location: str) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if not isinstance(value, str):
        raise WikiFormatError(f"{location}: unsupported scalar type {type(value).__name__}")
    if "\n" in value or "\r" in value or "\t" in value:
        raise WikiFormatError(f"{location}: control whitespace not allowed")
    lowered = value.lower()
    needs_quote = (
        not value
        or value != value.strip()
        or value in ("null", "true", "false", "~")
        or value.lower() in ("yes", "no", "on", "off")
        or value[0] in _FORBIDDEN_SCALAR_START
        or value[0] in ('"', "'", "#")
        or " #" in value
        or ": " in value
        or not _UNQUOTED_SAFE_RE.fullmatch(value)
    )
    if needs_quote or value.startswith("-"):
        return json.dumps(value)
    return value


def serialize_front_matter(metadata: Mapping[str, Any]) -> str:
    """Serialize validated metadata in canonical restricted-YAML form."""
    normalized = validate_page_metadata(metadata)
    lines = ["---"]
    for key in METADATA_KEYS:
        value = normalized[key]
        if key in ("provenance", "approval"):
            lines.append(f"{key}:")
            nested_keys = PROVENANCE_KEYS if key == "provenance" else APPROVAL_KEYS
            for nested_key in nested_keys:
                lines.append(
                    f"  {nested_key}: "
                    f"{_format_scalar(value[nested_key], f'{key}.{nested_key}')}"
                )
        else:
            lines.append(f"{key}: {_format_scalar(value, key)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def parse_page(text: str) -> tuple[dict[str, Any], str]:
    metadata, body = parse_front_matter(text)
    return validate_page_metadata(metadata), body


def _split_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith("|") and stripped.endswith("|")):
        raise WikiFormatError("table row must start and end with |")
    inner = stripped[1:-1]
    cells: list[str] = []
    current: list[str] = []
    index = 0
    while index < len(inner):
        char = inner[index]
        if char == "\\" and index + 1 < len(inner) and inner[index + 1] == "|":
            current.append("|")
            index += 2
            continue
        if char == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(char)
        index += 1
    cells.append("".join(current).strip())
    return cells


def _escape_table_cell(value: str, location: str) -> str:
    if "\n" in value or "\r" in value:
        raise WikiFormatError(f"{location}: newlines are not allowed")
    return value.replace("|", "\\|")


def parse_index(text: str) -> list[IndexRow]:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        raise WikiFormatError("index must contain header and separator rows")
    header = _split_table_row(lines[0])
    if header != ["ID", "Title", "Group", "Status", "Link"]:
        raise WikiFormatError("invalid index table header")
    separator = _split_table_row(lines[1])
    if separator != ["---", "---", "---", "---", "---"]:
        raise WikiFormatError("invalid index table separator")
    rows: list[IndexRow] = []
    for line_number, line in enumerate(lines[2:], start=3):
        cells = _split_table_row(line)
        if len(cells) != 5:
            raise WikiFormatError(f"index row {line_number}: expected 5 columns")
        row_id, title, group, status, link_cell = cells
        if not is_valid_wiki_id(row_id):
            raise WikiFormatError(f"index row {line_number}: invalid ID {row_id!r}")
        if not title:
            raise WikiFormatError(f"index row {line_number}: empty title")
        if group not in WIKI_GROUPS:
            raise WikiFormatError(f"index row {line_number}: invalid group {group!r}")
        if status not in WIKI_STATUSES:
            raise WikiFormatError(f"index row {line_number}: invalid status {status!r}")
        match = re.fullmatch(r"\[([^\]]+)\]\(([^)]+)\)", link_cell)
        if not match:
            raise WikiFormatError(f"index row {line_number}: invalid link cell")
        label, link_path = match.groups()
        if label != row_id:
            raise WikiFormatError(f"index row {line_number}: link label must match ID")
        expected_path = f"{group}/{row_id}.md"
        if link_path != expected_path:
            raise WikiFormatError(
                f"index row {line_number}: link path must be {expected_path}"
            )
        rows.append(IndexRow(row_id, title, group, status, link_path))
    return rows


def serialize_index(rows: Iterable[IndexRow]) -> str:
    normalized: list[IndexRow] = []
    seen: set[str] = set()
    for row in rows:
        if not is_valid_wiki_id(row.id):
            raise WikiFormatError(f"invalid ID: {row.id!r}")
        if not row.title:
            raise WikiFormatError("index row title must be non-empty")
        if row.group not in WIKI_GROUPS:
            raise WikiFormatError(f"invalid group: {row.group!r}")
        if row.status not in WIKI_STATUSES:
            raise WikiFormatError(f"invalid status: {row.status!r}")
        expected_path = f"{row.group}/{row.id}.md"
        if row.link_path != expected_path:
            raise WikiFormatError(f"link path must be {expected_path}")
        if row.id in seen:
            raise WikiFormatError(f"duplicate ID in index: {row.id}")
        seen.add(row.id)
        normalized.append(row)
    normalized.sort(key=lambda row: (WIKI_GROUPS.index(row.group), row.id))
    lines = [
        "| ID | Title | Group | Status | Link |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in normalized:
        title = _escape_table_cell(row.title, f"row {row.id}")
        lines.append(
            f"| {row.id} | {title} | {row.group} | {row.status} | "
            f"[{row.id}]({row.link_path}) |"
        )
    return "\n".join(lines) + "\n"


def resolve_wiki_link(page_path: str, link_path: str) -> str:
    """Resolve a relative wiki link from page_path (both relative to wiki/)."""
    if not link_path or link_path.startswith("/") or "\\" in link_path:
        raise WikiFormatError(f"invalid relative wiki link: {link_path!r}")
    normalized_page = posixpath.normpath(page_path)
    if normalized_page.startswith("../") or normalized_page == "..":
        raise WikiFormatError(f"invalid wiki page path: {page_path!r}")
    resolved = posixpath.normpath(
        posixpath.join(posixpath.dirname(normalized_page), link_path)
    )
    if resolved.startswith("../") or resolved == "..":
        raise WikiFormatError(f"wiki link escapes wiki root: {link_path!r}")
    return resolved


def resolve_source_link(page_path: str, link_path: str) -> str:
    """Resolve a relative Sources link against the workspace (page_path is wiki-relative)."""
    if not link_path or link_path.startswith("/") or "\\" in link_path:
        raise WikiFormatError(f"invalid relative source link: {link_path!r}")
    normalized_page = posixpath.normpath(page_path)
    if normalized_page.startswith("../") or normalized_page == "..":
        raise WikiFormatError(f"invalid wiki page path: {page_path!r}")
    resolved = posixpath.normpath(
        posixpath.join("wiki", posixpath.dirname(normalized_page), link_path)
    )
    if resolved in ("", ".", "..") or resolved.startswith("../"):
        raise WikiFormatError(f"source link escapes workspace root: {link_path!r}")
    return resolved


def parse_links(text: str, *, page_path: str | None = None) -> list[WikiLink]:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == "## Links":
            start = index + 1
            break
    if start is None:
        return []
    section: list[str] = []
    for line in lines[start:]:
        if line.startswith("## "):
            break
        section.append(line)
    links: list[WikiLink] = []
    for line in section:
        stripped = line.strip()
        if not stripped:
            continue
        match = re.fullmatch(
            r"- ([^:]+): \[([^\]]+)\]\(([^)]+)\)", stripped
        )
        if not match:
            raise WikiFormatError(f"invalid links bullet: {stripped!r}")
        kind, label, path = match.groups()
        if kind not in WIKI_LINK_TYPES:
            raise WikiFormatError(f"invalid link type: {kind!r}")
        if not label or not path:
            raise WikiFormatError("link label and path must be non-empty")
        if not path.endswith(".md"):
            raise WikiFormatError(f"link target must be a Markdown file: {path!r}")
        if page_path is not None:
            if kind == "Sources":
                resolve_source_link(page_path, path)
            else:
                resolved = resolve_wiki_link(page_path, path)
                if Path(resolved).stem != Path(path).stem:
                    raise WikiFormatError("link target ID mismatch")
        links.append(WikiLink(kind, label, path))
    return links


def serialize_links(links: Iterable[WikiLink]) -> str:
    normalized = list(links)
    for link in normalized:
        if link.kind not in WIKI_LINK_TYPES:
            raise WikiFormatError(f"invalid link type: {link.kind!r}")
        if not link.label or not link.path.endswith(".md"):
            raise WikiFormatError("link label and .md path are required")
    normalized.sort(
        key=lambda link: (WIKI_LINK_TYPES.index(link.kind), link.path, link.label)
    )
    lines = ["## Links", ""]
    for link in normalized:
        lines.append(f"- {link.kind}: [{link.label}]({link.path})")
    return "\n".join(lines) + "\n"


def _template_page(
    page_id: str,
    page_type: str,
    title: str,
    command: str,
    sections: tuple[str, ...],
) -> str:
    metadata = {
        "id": page_id,
        "type": page_type,
        "title": title,
        "status": "draft",
        "created": "YYYY-MM-DD",
        "updated": "YYYY-MM-DD",
        "provenance": {"command": command, "base": None, "dirty": False},
        "approval": {
            "required": True,
            "approved_by": None,
            "approved_at": None,
            "evidence": None,
        },
        "supersedes": None,
    }
    body_lines = ["", f"# {title}", ""]
    for section in sections:
        body_lines.extend([f"## {section}", "", ""])
    return serialize_front_matter(metadata) + "\n".join(body_lines).rstrip() + "\n"


PAGE_TEMPLATES: dict[str, str] = {
    "requirement.md": _template_page(
        "REQ-001",
        "requirement",
        "Short requirement title",
        "/analyse-requirements",
        (
            "Raw input",
            "Clarifications",
            "Constraints",
            "Problem/goal",
            "Actors",
            "Scope/non-goals",
            "Acceptance intent",
            "Open questions",
            "Links",
        ),
    ),
    "user-story.md": _template_page(
        "US-001",
        "user-story",
        "Short user story title",
        "/build-user-stories",
        (
            "Story",
            "Acceptance criteria",
            "Definition of Ready",
            "Definition of Done",
            "Dependencies/spikes",
            "Size and confidence",
            "Open questions",
            "Links",
        ),
    ),
    "milestone.md": _template_page(
        "MS-001",
        "milestone",
        "Short milestone title",
        "/build-project-plan",
        (
            "Goal",
            "Scope",
            "Exit criteria",
            "Verification",
            "Risks/buffers/assumptions",
            "Links",
        ),
    ),
    "iteration.md": _template_page(
        "ITER-001",
        "iteration",
        "Short iteration title",
        "/build-project-plan",
        ("Bounded slice", "Exit criteria", "Verification", "Links"),
    ),
    "design.md": _template_page(
        "DESIGN-001",
        "design",
        "Short design title",
        "/build-design",
        (
            "Context",
            "Options considered",
            "Decision",
            "Consequences",
            "Invariants",
            "Security",
            "UX",
            "Testing/verification",
            "Related IDs",
            "Links",
        ),
    ),
    "adr.md": _template_page(
        "ADR-001",
        "adr",
        "Short decision title",
        "/build-design",
        (
            "Context",
            "Options considered",
            "Decision",
            "Consequences",
            "Invariants",
            "Security",
            "UX",
            "Testing/verification",
            "Related IDs",
            "Links",
        ),
    ),
}

SCAFFOLD_DIRS: tuple[str, ...] = (
    "wiki",
    *(f"wiki/{group}" for group in WIKI_GROUPS),
    "wiki/templates",
)

SCAFFOLD_FILES: dict[str, str] = {
    "wiki/index.md": serialize_index([]),
    **{
        f"wiki/templates/{name}": content
        for name, content in PAGE_TEMPLATES.items()
    },
}


def validate_scaffold_paths(project_root: Path) -> None:
    """Validate all scaffold targets before any write."""
    root = project_root / "wiki"
    if root.exists() and not root.is_dir():
        raise WikiScaffoldError(f"wiki path is not a directory: {root}")
    for group in WIKI_GROUPS:
        path = project_root / "wiki" / group
        if path.exists() and not path.is_dir():
            raise WikiScaffoldError(f"wiki group path is not a directory: {path}")
    templates_dir = project_root / "wiki" / "templates"
    if templates_dir.exists() and not templates_dir.is_dir():
        raise WikiScaffoldError(f"wiki templates path is not a directory: {templates_dir}")
    for relative in SCAFFOLD_FILES:
        path = project_root / relative
        if path.exists() and not path.is_file():
            raise WikiScaffoldError(f"wiki scaffold file target is not a regular file: {path}")


def scaffold_wiki(
    project_root: Path,
    *,
    dry_run: bool = False,
    on_conflict: str = "backup",
    changes: list[str] | None = None,
    timestamp: str | None = None,
) -> WikiScaffoldReport:
    """Create or refresh the canonical empty wiki scaffold idempotently."""
    if on_conflict not in ("backup", "skip"):
        raise ValueError(f"unknown conflict policy: {on_conflict}")
    validate_scaffold_paths(project_root)
    report = WikiScaffoldReport(wiki_root=project_root / "wiki")
    change_lines = changes if changes is not None else []
    ts = timestamp or timestamp_now()
    backup_dir = project_root / "wiki" / "backups"

    for relative_dir in SCAFFOLD_DIRS:
        path = project_root / relative_dir
        if path.is_dir():
            continue
        report.created_dirs.append(path)
        change_lines.append(f"mkdir {path}")
        if not dry_run:
            path.mkdir(parents=True, exist_ok=True)
            if relative_dir == "wiki":
                path.chmod(0o755)
            elif path.parent == project_root / "wiki":
                path.chmod(0o755)
            elif path.parent == project_root / "wiki" / "templates":
                path.chmod(0o755)

    for relative, content in SCAFFOLD_FILES.items():
        target = project_root / relative
        if target.is_file() and target.read_text(encoding="utf-8") == content:
            report.unchanged.append(target)
            continue
        customized = target.exists()
        if customized and on_conflict == "skip":
            report.skipped.append(target)
            change_lines.append(f"preserve {target}")
            continue
        if customized:
            backup = next_backup_path(target, timestamp=ts, backup_dir=backup_dir)
            report.backed_up.append((target, backup))
            change_lines.append(f"backup {target} -> {backup}")
        if dry_run:
            if customized:
                report.updated.append(target)
            else:
                report.created.append(target)
            change_lines.append(f"write {target}")
            continue
        if target.parent.exists():
            parent_existed = True
        else:
            parent_existed = False
            target.parent.mkdir(parents=True, exist_ok=True)
            target.parent.chmod(0o755)
        if customized:
            backup_dir_existed = backup_dir.exists()
            backup = backup_file(target, timestamp=ts, backup_dir=backup_dir)
            if not backup_dir_existed:
                backup_dir.chmod(0o700)
            report.backed_up[-1] = (target, backup)
            atomic_write_text(target, content, mode=0o644)
            report.updated.append(target)
        else:
            atomic_write_text(target, content, mode=0o644)
            report.created.append(target)
        change_lines.append(f"write {target}")
    return report
