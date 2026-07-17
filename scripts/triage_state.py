#!/usr/bin/env python3
"""Queue-decision state helpers for source triage."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from vault_common import VaultError


VALID_TRIAGE_STATUSES = {"selected", "deferred", "excluded"}


def load_triage(path: Path) -> dict[str, dict]:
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
            raise VaultError(f"triage.jsonl 第 {line_number} 行不是有效 JSON") from exc
        source_path = entry.get("path")
        status = entry.get("status")
        if not isinstance(source_path, str) or not source_path:
            raise VaultError(f"triage.jsonl 第 {line_number} 行缺少 path")
        if status not in VALID_TRIAGE_STATUSES:
            raise VaultError(f"triage.jsonl 第 {line_number} 行状态无效：{status}")
        if source_path in entries:
            raise VaultError(f"triage.jsonl 包含重复路径：{source_path}")
        entries[source_path] = entry
    return entries


def atomic_write_triage(path: Path, entries: dict[str, dict]) -> None:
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
                    json.dumps(entries[source_path], ensure_ascii=False, sort_keys=True)
                    + "\n"
                )
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and Path(temporary_name).exists():
            Path(temporary_name).unlink()


def queue_status(item: dict, triage: dict[str, dict]) -> tuple[str, bool]:
    scan_status = item["status"]
    if scan_status == "unchanged":
        return "processed", False
    if scan_status != "new":
        return "needs_attention", False
    decision = triage.get(item["path"])
    if not decision:
        return "pending", False
    stale = decision.get("hash") != item.get("hash")
    return ("pending" if stale else str(decision["status"]), stale)
