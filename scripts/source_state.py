#!/usr/bin/env python3
"""Source discovery and JSONL state helpers."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from vault_common import Layout, VaultError, is_same_or_child, safe_target


DEFAULT_EXTENSIONS = {
    ".md",
    ".txt",
    ".pdf",
    ".docx",
    ".html",
    ".htm",
    ".epub",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_roots(layout: Layout) -> tuple[str, ...]:
    return tuple(dict.fromkeys((layout.inbox, layout.clippings, *layout.sources)))


def is_source_path(relative: str, layout: Layout) -> bool:
    return any(is_same_or_child(relative, root) for root in source_roots(layout))


def collect_sources(
    vault: Path,
    layout: Layout,
    extensions: Iterable[str] | None = None,
    excluded_files: Iterable[str] | None = None,
) -> tuple[dict[str, dict], list[str]]:
    allowed = {
        item.lower() if item.startswith(".") else f".{item.lower()}"
        for item in (extensions or DEFAULT_EXTENSIONS)
    }
    files: dict[str, dict] = {}
    warnings: list[str] = []
    excluded = set(excluded_files or ())
    for root_relative in source_roots(layout):
        root = safe_target(vault, root_relative)
        if not root.is_dir():
            warnings.append(f"来源目录不存在：{root_relative}")
            continue
        for candidate in root.rglob("*"):
            lexical_relative = candidate.relative_to(vault).as_posix()
            if lexical_relative in excluded:
                continue
            parts_below_root = candidate.relative_to(root).parts
            if any(part.startswith(".") for part in parts_below_root):
                continue
            if candidate.suffix.lower() not in allowed:
                continue
            try:
                resolved = safe_target(vault, lexical_relative)
            except VaultError:
                warnings.append(f"跳过越出 Vault 的链接：{lexical_relative}")
                continue
            if not resolved.is_file():
                continue
            stat = resolved.stat()
            files[lexical_relative] = {
                "path": lexical_relative,
                "hash": sha256_file(resolved),
                "size": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
            }
    return dict(sorted(files.items())), sorted(set(warnings))


def load_state(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    entries: dict[str, dict] = {}
    for line_number, raw_line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not raw_line.strip():
            continue
        try:
            entry = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            raise VaultError(
                f"sources.jsonl 第 {line_number} 行不是有效 JSON"
            ) from exc
        source_path = entry.get("path")
        if not isinstance(source_path, str) or not source_path:
            raise VaultError(f"sources.jsonl 第 {line_number} 行缺少 path")
        if source_path in entries:
            raise VaultError(f"sources.jsonl 包含重复路径：{source_path}")
        entries[source_path] = entry
    return entries


def atomic_write_state(path: Path, entries: dict[str, dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_name = handle.name
            for source_path in sorted(entries, key=str.casefold):
                handle.write(
                    json.dumps(
                        entries[source_path],
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    + "\n"
                )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and Path(temporary_name).exists():
            Path(temporary_name).unlink()


def scan_state(current: dict[str, dict], state: dict[str, dict]) -> dict:
    current_paths = set(current)
    state_paths = set(state)
    new_paths = current_paths - state_paths
    missing_paths = state_paths - current_paths

    new_by_hash: dict[str, list[str]] = {}
    missing_by_hash: dict[str, list[str]] = {}
    for source_path in new_paths:
        new_by_hash.setdefault(current[source_path]["hash"], []).append(source_path)
    for source_path in missing_paths:
        previous_hash = state[source_path].get("hash")
        if previous_hash:
            missing_by_hash.setdefault(previous_hash, []).append(source_path)

    moved_to_from: dict[str, str] = {}
    for source_hash, destinations in new_by_hash.items():
        origins = missing_by_hash.get(source_hash, [])
        if len(destinations) == 1 and len(origins) == 1:
            moved_to_from[destinations[0]] = origins[0]

    consumed_missing = set(moved_to_from.values())
    items: list[dict] = []
    counts = {
        "new": 0,
        "changed": 0,
        "moved": 0,
        "missing": 0,
        "failed": 0,
        "unchanged": 0,
    }

    for source_path, metadata in current.items():
        if source_path in state:
            previous = state[source_path]
            if metadata["hash"] != previous.get("hash"):
                item = {
                    **metadata,
                    "status": "changed",
                    "previous_hash": previous.get("hash"),
                }
            elif previous.get("status") == "failed":
                item = {
                    **metadata,
                    "status": "failed",
                    "error": previous.get("error"),
                }
            else:
                item = {**metadata, "status": "unchanged"}
        elif source_path in moved_to_from:
            item = {
                **metadata,
                "status": "moved",
                "moved_from": moved_to_from[source_path],
            }
        else:
            item = {**metadata, "status": "new"}
        counts[item["status"]] += 1
        items.append(item)

    for source_path in sorted(missing_paths - consumed_missing, key=str.casefold):
        previous = state[source_path]
        items.append(
            {
                "path": source_path,
                "status": "missing",
                "previous_hash": previous.get("hash"),
                "previous_status": previous.get("status"),
            }
        )
        counts["missing"] += 1

    order = {
        "new": 0,
        "changed": 1,
        "moved": 2,
        "failed": 3,
        "missing": 4,
        "unchanged": 5,
    }
    items.sort(key=lambda item: (order[item["status"]], item["path"].casefold()))
    return {"counts": counts, "items": items}
