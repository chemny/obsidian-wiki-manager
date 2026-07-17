#!/usr/bin/env python3
"""Shared Markdown, frontmatter, Wikilink, and atomic-write helpers."""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from vault_common import VaultError, safe_target


WIKILINK_RE = re.compile(r"\[\[([^\]]*)\]\]")
HEADING_RE = re.compile(r"^#\s+(.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class WikiPage:
    path: Path
    relative: str
    target: str
    title: str
    page_type: str
    aliases: tuple[str, ...]
    text: str
    metadata: dict[str, object]


def _scalar(value: str) -> object:
    value = value.strip()
    if not value:
        return ""
    if value in {"null", "~"}:
        return None
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        return [item.strip().strip('"').strip("'") for item in inner.split(",")]
    if value.startswith('"'):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            pass
    return value.strip('"').strip("'")


def parse_frontmatter_text(text: str) -> dict[str, object]:
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.DOTALL)
    if not match:
        return {}
    values: dict[str, object] = {}
    list_key: str | None = None
    for raw_line in match.group(1).splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip())
        if indent and stripped.startswith("- ") and list_key:
            current = values.setdefault(list_key, [])
            if isinstance(current, list):
                current.append(_scalar(stripped[2:]))
            continue
        if ":" not in stripped:
            continue
        key, raw_value = stripped.split(":", 1)
        key = key.strip()
        parsed = _scalar(raw_value)
        values[key] = parsed
        list_key = key if parsed == "" else None
        if list_key:
            values[key] = []
    return values


def page_from_path(path: Path, wiki_root: Path) -> WikiPage:
    text = path.read_text(encoding="utf-8")
    metadata = parse_frontmatter_text(text)
    heading = HEADING_RE.search(text)
    title = heading.group(1).strip() if heading else path.stem
    raw_aliases = metadata.get("aliases", [])
    if isinstance(raw_aliases, str):
        aliases = (raw_aliases,) if raw_aliases else ()
    elif isinstance(raw_aliases, list):
        aliases = tuple(str(item) for item in raw_aliases if str(item).strip())
    else:
        aliases = ()
    relative_wiki = path.relative_to(wiki_root).as_posix()
    return WikiPage(
        path=path,
        relative=relative_wiki,
        target=Path(relative_wiki).with_suffix("").as_posix(),
        title=title,
        page_type=str(metadata.get("type", "")),
        aliases=aliases,
        text=text,
        metadata=metadata,
    )


def collect_pages(wiki_root: Path, include_index: bool = False) -> list[WikiPage]:
    pages: list[WikiPage] = []
    if not wiki_root.is_dir():
        raise VaultError(f"Wiki 目录不存在：{wiki_root}")
    for path in sorted(wiki_root.rglob("*.md"), key=lambda item: item.as_posix().casefold()):
        relative = path.relative_to(wiki_root)
        if any(part.startswith(".") for part in relative.parts):
            continue
        if not include_index and relative.as_posix() == "index.md":
            continue
        pages.append(page_from_path(path, wiki_root))
    return pages


def parse_wikilinks(text: str) -> list[str]:
    targets: list[str] = []
    for match in WIKILINK_RE.finditer(text):
        inside = match.group(1).strip()
        target = inside.split("|", 1)[0].split("#", 1)[0].strip()
        targets.append(target)
    return targets


def link_catalog(pages: Iterable[WikiPage]) -> dict[str, list[WikiPage]]:
    catalog: dict[str, list[WikiPage]] = {}
    for page in pages:
        keys = {page.target, Path(page.target).name, page.title, *page.aliases}
        for key in keys:
            normalized = key.strip().replace("\\", "/").removesuffix(".md").casefold()
            if normalized:
                catalog.setdefault(normalized, []).append(page)
    return catalog


def resolve_link(target: str, catalog: dict[str, list[WikiPage]]) -> list[WikiPage]:
    normalized = target.strip().replace("\\", "/").removesuffix(".md").casefold()
    matches = catalog.get(normalized, [])
    unique = {page.relative: page for page in matches}
    return sorted(unique.values(), key=lambda page: page.relative.casefold())


def validate_links(text: str, pages: list[WikiPage]) -> dict:
    catalog = link_catalog(pages)
    items: list[dict] = []
    counts = {"valid": 0, "missing": 0, "ambiguous": 0, "empty": 0}
    for target in parse_wikilinks(text):
        if not target:
            status = "empty"
            matches: list[WikiPage] = []
        else:
            matches = resolve_link(target, catalog)
            status = "valid" if len(matches) == 1 else ("missing" if not matches else "ambiguous")
        counts[status] += 1
        items.append(
            {
                "target": target,
                "status": status,
                "matches": [page.relative for page in matches],
            }
        )
    return {"valid": not any(counts[key] for key in ("missing", "ambiguous", "empty")), "counts": counts, "items": items}


def require_relative_file(vault: Path, relative: str, label: str = "文件") -> Path:
    target = safe_target(vault, relative)
    if not target.is_file():
        raise VaultError(f"{label}不存在：{relative}")
    return target


def atomic_write_text(path: Path, content: str) -> None:
    temporary_name: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
        ) as handle:
            temporary_name = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and Path(temporary_name).exists():
            Path(temporary_name).unlink()


def append_operation(path: Path, heading: str, lines: Iterable[str]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"\n## {heading}\n")
        for line in lines:
            handle.write(f"{line}\n")
