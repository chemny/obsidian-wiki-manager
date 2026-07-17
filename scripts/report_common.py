#!/usr/bin/env python3
"""Shared preview-first Markdown report helpers."""

from __future__ import annotations

from pathlib import Path

from vault_common import VaultError, safe_target
from wiki_common import atomic_write_text


def write_system_report(
    vault: Path,
    system_root: str,
    relative: str,
    content: str,
    write: bool,
) -> tuple[str, bool, str]:
    normalized = Path(relative).as_posix().strip("/")
    if not normalized or Path(normalized).suffix.lower() != ".md":
        raise VaultError("报告路径必须是 Reports 下的 Markdown 文件")
    target_relative = f"{system_root}/Reports/{normalized}"
    target = safe_target(vault, target_relative)
    before = target.read_text(encoding="utf-8") if target.is_file() else None
    if not write:
        return "preview", False, target_relative
    if before == content:
        return "unchanged", False, target_relative
    atomic_write_text(target, content)
    return "updated", True, target_relative
