"""Demand-driven deterministic checks for the project wiki (L1)."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from . import wiki
from .version import TOOLKIT_VERSION

_GROUP_PREFIXES: dict[str, tuple[str, ...]] = {
    "requirements": ("REQ-",),
    "user-stories": ("US-",),
    "project-plan": ("MS-", "ITER-"),
    "architecture-design": ("DESIGN-", "ADR-"),
}
_RECIPROCAL_KIND = {
    "Upstream": "Downstream",
    "Downstream": "Upstream",
    "Supersedes": "Superseded by",
    "Superseded by": "Supersedes",
}
_HEX_RE = re.compile(r"^[0-9a-fA-F]{40}$|^[0-9a-fA-F]{64}$")
_MD_LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


@dataclass(frozen=True)
class Finding:
    severity: str
    code: str
    message: str
    path: str | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "severity": self.severity,
            "code": self.code,
            "path": self.path,
            "message": self.message,
        }


def _git(root: Path, *args: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except (OSError, FileNotFoundError):
        return None


def _source_paths(root: Path, wiki_rel: str, body: str) -> list[str]:
    page_file = root / "wiki" / wiki_rel
    collected: set[str] = set()
    for match in _MD_LINK_RE.finditer(body):
        target = match.group(1).strip()
        if not target or target.startswith(("#", "http://", "https://", "mailto:")):
            continue
        target = target.split("#", 1)[0]
        candidate = os.path.normpath(str(page_file.parent / target))
        candidate_path = Path(candidate)
        try:
            candidate_path.relative_to(root)
        except ValueError:
            continue
        if candidate_path.is_file():
            collected.add(candidate_path.relative_to(root).as_posix())
    return sorted(collected)


def check_wiki(root: Path) -> list[Finding]:
    findings: list[Finding] = []
    seen: set[tuple[str, str, str | None, str]] = set()

    def add(severity: str, code: str, message: str, path: str | None = None) -> None:
        key = (severity, code, path, message)
        if key in seen:
            return
        seen.add(key)
        findings.append(Finding(severity, code, message, path))

    wiki_dir = root / "wiki"
    if not wiki_dir.is_dir():
        add("error", "wiki-missing", "wiki directory not found", "wiki")
        return findings

    index_rows: dict[str, wiki.IndexRow] = {}
    index_path = wiki_dir / "index.md"
    if not index_path.is_file():
        add("error", "index-missing", "wiki/index.md not found", "wiki/index.md")
    else:
        try:
            rows = wiki.parse_index(index_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError) as exc:
            add("error", "index-unreadable", str(exc), "wiki/index.md")
        except wiki.WikiFormatError as exc:
            add("error", "index-malformed", str(exc), "wiki/index.md")
        else:
            for row in rows:
                if row.id in index_rows:
                    add("error", "duplicate-index-id", f"duplicate index row {row.id}", "wiki/index.md")
                else:
                    index_rows[row.id] = row

    pages: dict[str, tuple[dict, str]] = {}
    page_ids: dict[str, str] = {}
    for group in wiki.WIKI_GROUPS:
        group_dir = wiki_dir / group
        if not group_dir.is_dir():
            add("error", "group-missing", f"wiki group directory missing: {group}", f"wiki/{group}")
            continue
        for page_path in sorted(group_dir.glob("*.md")):
            rel = page_path.relative_to(wiki_dir).as_posix()
            display_path = f"wiki/{rel}"
            try:
                text = page_path.read_text(encoding="utf-8")
                metadata, body = wiki.parse_page(text)
            except (OSError, UnicodeDecodeError) as exc:
                add("error", "page-unreadable", str(exc), display_path)
                continue
            except wiki.WikiFormatError as exc:
                add("error", "page-malformed", str(exc), display_path)
                continue
            pages[rel] = (metadata, body)
            page_id = metadata["id"]
            if page_path.stem != page_id:
                add(
                    "error",
                    "id-filename-mismatch",
                    f"filename {page_path.name} does not match metadata id {page_id}",
                    display_path,
                )
            allowed_prefixes = _GROUP_PREFIXES[group]
            if not page_id.startswith(allowed_prefixes):
                add(
                    "error",
                    "id-group-mismatch",
                    f"id {page_id} does not match group {group}",
                    display_path,
                )
            if page_id in page_ids:
                add(
                    "error",
                    "duplicate-page-id",
                    f"duplicate page id {page_id} (also in {page_ids[page_id]})",
                    display_path,
                )
            else:
                page_ids[page_id] = rel

    for rel, (metadata, _body) in pages.items():
        display_path = f"wiki/{rel}"
        row = index_rows.get(metadata["id"])
        if row is None:
            add(
                "error",
                "index-incomplete",
                f"page {metadata['id']} is missing from wiki/index.md",
                display_path,
            )
        else:
            expected_group = rel.split("/", 1)[0]
            if row.group != expected_group:
                add(
                    "error",
                    "index-mismatch",
                    f"index group {row.group} != page group {expected_group}",
                    display_path,
                )
            if row.title != metadata["title"]:
                add(
                    "error",
                    "index-mismatch",
                    "index title does not match page title",
                    display_path,
                )
            if row.status != metadata["status"]:
                add(
                    "error",
                    "index-mismatch",
                    f"index status {row.status} != page status {metadata['status']}",
                    display_path,
                )
            if row.link_path != f"{expected_group}/{metadata['id']}.md":
                add(
                    "error",
                    "index-mismatch",
                    "index link path does not match page path",
                    display_path,
                )
    for row in index_rows.values():
        expected = wiki_dir / row.group / f"{row.id}.md"
        if not expected.is_file():
            add(
                "error",
                "index-orphan",
                f"index row {row.id} has no page at {row.group}/{row.id}.md",
                "wiki/index.md",
            )

    resolved_links: dict[str, list[tuple[wiki.WikiLink, str]]] = {}
    for rel, (_metadata, body) in pages.items():
        display_path = f"wiki/{rel}"
        try:
            links = wiki.parse_links(body, page_path=rel)
        except wiki.WikiFormatError as exc:
            add("error", "links-malformed", str(exc), display_path)
            resolved_links[rel] = []
            continue
        resolved: list[tuple[wiki.WikiLink, str]] = []
        for link in links:
            try:
                if link.kind == "Sources":
                    target_rel = wiki.resolve_source_link(rel, link.path)
                else:
                    target_rel = wiki.resolve_wiki_link(rel, link.path)
            except wiki.WikiFormatError as exc:
                add("error", "link-invalid", str(exc), display_path)
                continue
            resolved.append((link, target_rel))
            exists = (
                (root / target_rel).is_file()
                if link.kind == "Sources"
                else (wiki_dir / target_rel).is_file()
            )
            if not exists:
                add(
                    "error",
                    "source-link-missing" if link.kind == "Sources" else "link-target-missing",
                    f"{link.kind} link target does not exist: {target_rel}",
                    display_path,
                )
        resolved_links[rel] = resolved

    for rel, links in resolved_links.items():
        display_path = f"wiki/{rel}"
        for link, target_rel in links:
            expected_kind = _RECIPROCAL_KIND.get(link.kind)
            if expected_kind is None:
                continue
            target_links = resolved_links.get(target_rel)
            if target_links is None:
                continue
            reciprocal = any(
                back.kind == expected_kind and back_resolved == rel
                for back, back_resolved in target_links
            )
            if not reciprocal:
                code = "link-asymmetry" if link.kind in ("Upstream", "Downstream") else "supersedes-link-asymmetry"
                add(
                    "warning",
                    code,
                    f"{link.kind} link to {target_rel} lacks reciprocal {expected_kind} link on {target_rel}",
                    display_path,
                )

    git_check = _git(root, "rev-parse", "--is-inside-work-tree")
    git_available = bool(
        git_check is not None
        and git_check.returncode == 0
        and git_check.stdout.strip() == "true"
    )
    head = None
    if git_available:
        head_result = _git(root, "rev-parse", "HEAD")
        if head_result is not None and head_result.returncode == 0:
            head = head_result.stdout.strip()

    for rel, (metadata, body) in pages.items():
        display_path = f"wiki/{rel}"
        page_id = metadata["id"]
        supersedes = metadata["supersedes"]
        if supersedes is not None:
            if supersedes == page_id:
                add("error", "supersedes-self", "page supersedes itself", display_path)
            elif supersedes not in page_ids:
                add(
                    "error",
                    "supersedes-unknown",
                    f"supersedes references unknown id {supersedes}",
                    display_path,
                )
        if metadata["status"] == "superseded":
            has_superseded_link = any(
                link.kind == "Superseded by" for link, _ in resolved_links.get(rel, [])
            )
            if supersedes is None and not has_superseded_link:
                add(
                    "warning",
                    "superseded-unlinked",
                    "status is superseded but no replacement supersedes link is recorded",
                    display_path,
                )

        provenance = metadata["provenance"]
        base = provenance["base"]
        if provenance["dirty"]:
            add(
                "warning",
                "provenance-dirty",
                "provenance.dirty is true; verify against current sources",
                display_path,
            )
        if base is None:
            add(
                "warning",
                "staleness-unknown",
                "provenance.base is null; staleness cannot be determined",
                display_path,
            )
            continue
        if not _HEX_RE.fullmatch(base):
            add(
                "error",
                "provenance-base-invalid",
                "provenance.base must be a full git commit SHA or null",
                display_path,
            )
            continue
        if not git_available or head is None:
            add(
                "warning",
                "staleness-unknown",
                "provenance.base cannot be checked outside a git work tree",
                display_path,
            )
            continue
        exists = _git(root, "cat-file", "-e", f"{base}^{{commit}}")
        if exists is None or exists.returncode != 0:
            add(
                "error",
                "provenance-base-unknown",
                f"provenance.base commit not found: {base}",
                display_path,
            )
            continue
        source_paths = _source_paths(root, rel, body)
        if source_paths:
            diff = _git(root, "diff", "--name-only", base, "HEAD", "--", *source_paths)
            if diff is None or diff.returncode != 0:
                add(
                    "warning",
                    "staleness-unknown",
                    "could not compare linked sources against provenance base",
                    display_path,
                )
            else:
                changed = [line for line in diff.stdout.splitlines() if line]
                if changed:
                    add(
                        "warning",
                        "stale-source-changed",
                        "linked source(s) changed since base: " + ", ".join(changed),
                        display_path,
                    )
        elif base.lower() != head.lower():
            add(
                "warning",
                "staleness-unknown",
                "provenance.base differs from HEAD and no linked source paths were found",
                display_path,
            )
    return findings


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vibe-toolkit wiki-checks",
        description="Run demand-driven deterministic checks on the project wiki.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="Project root containing wiki/ (default: current directory).",
    )
    parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Emit findings as JSON.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"vibe-toolkit {TOOLKIT_VERSION}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    root = (args.root or Path.cwd()).expanduser().resolve()
    if not root.is_dir():
        print(f"Error: project root not found: {root}", file=sys.stderr)
        return 1
    findings = check_wiki(root)
    if args.json_output:
        print(json.dumps([finding.as_dict() for finding in findings], indent=2))
    else:
        for finding in findings:
            location = f" [{finding.path}]" if finding.path else ""
            print(f"{finding.severity}: {finding.code}{location}: {finding.message}")
        errors = sum(1 for finding in findings if finding.severity == "error")
        warnings = len(findings) - errors
        if not findings:
            print(f"Wiki checks passed: {root / 'wiki'}")
        else:
            print(f"Wiki checks: {errors} error(s), {warnings} warning(s)")
    return 1 if any(finding.severity == "error" for finding in findings) else 0


if __name__ == "__main__":
    raise SystemExit(main())
