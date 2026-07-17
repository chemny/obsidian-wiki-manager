#!/usr/bin/env python3
"""Checksum-verified ZIP backup helpers."""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from vault_common import VaultError, safe_target
from versioning import sha256_bytes


MANIFEST_NAME = "OWM-BACKUP-MANIFEST.json"


def backup_candidates(vault: Path, layout, scope: str, output: Path | None = None) -> list[Path]:
    candidates: list[Path] = []
    if scope == "managed":
        for relative in ("AGENTS.md", "CLAUDE.md", f"{layout.wiki}/index.md"):
            path = safe_target(vault, relative)
            if path.is_file() and not path.is_symlink():
                candidates.append(path)
        system = safe_target(vault, layout.system)
        if system.is_dir():
            candidates.extend(path for path in system.rglob("*") if path.is_file() and not path.is_symlink())
    elif scope == "full":
        for path in vault.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(vault)
            if relative.parts and relative.parts[0] == ".obsidian":
                continue
            if output and path.resolve() == output.resolve():
                continue
            candidates.append(path)
    else:
        raise VaultError(f"不支持的备份范围：{scope}")
    return sorted(set(candidates), key=lambda path: path.relative_to(vault).as_posix().casefold())


def create_backup(vault: Path, output: Path, files: Iterable[Path], scope: str) -> dict:
    vault = vault.resolve()
    output = output.expanduser().resolve()
    if output.exists():
        raise VaultError(f"备份文件已存在，拒绝覆盖：{output}")
    entries = []
    payloads: list[tuple[str, bytes]] = []
    for path in files:
        resolved = path.resolve()
        try:
            relative = resolved.relative_to(vault).as_posix()
        except ValueError as exc:
            raise VaultError(f"备份文件越出 Vault：{path}") from exc
        if path.is_symlink() or not path.is_file():
            raise VaultError(f"备份只接受普通文件：{relative}")
        data = path.read_bytes()
        payloads.append((relative, data))
        entries.append({"path": relative, "sha256": sha256_bytes(data), "size": len(data)})
    manifest = {
        "format": 1,
        "manager": "obsidian-wiki-manager",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": scope,
        "files": entries,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, prefix=f".{output.name}.", suffix=".tmp", delete=False) as handle:
            temporary_name = handle.name
        with zipfile.ZipFile(temporary_name, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for relative, data in payloads:
                archive.writestr(relative, data)
            archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        os.replace(temporary_name, output)
    finally:
        if temporary_name and Path(temporary_name).exists():
            Path(temporary_name).unlink()
    return {"output": str(output), "scope": scope, "files": len(entries), "manifest": manifest}


def load_verified_backup(archive_path: Path) -> tuple[dict, dict[str, bytes]]:
    if not archive_path.is_file():
        raise VaultError(f"备份文件不存在：{archive_path}")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            names = archive.namelist()
            if len(names) != len(set(names)):
                raise VaultError("备份包含重复路径")
            if MANIFEST_NAME not in names:
                raise VaultError("备份缺少校验清单")
            manifest = json.loads(archive.read(MANIFEST_NAME))
            if manifest.get("manager") != "obsidian-wiki-manager" or manifest.get("format") != 1:
                raise VaultError("备份格式或 manager 不匹配")
            entries = manifest.get("files")
            if not isinstance(entries, list):
                raise VaultError("备份清单 files 无效")
            expected_names = {str(entry.get("path", "")) for entry in entries}
            actual_names = set(names) - {MANIFEST_NAME}
            if expected_names != actual_names:
                raise VaultError("备份内容与清单路径不一致")
            payloads: dict[str, bytes] = {}
            for entry in entries:
                relative = str(entry.get("path", ""))
                if not relative or relative.startswith(("/", "\\")) or ".." in Path(relative).parts:
                    raise VaultError(f"备份包含不安全路径：{relative}")
                data = archive.read(relative)
                if len(data) != entry.get("size") or sha256_bytes(data) != entry.get("sha256"):
                    raise VaultError(f"备份校验失败：{relative}")
                payloads[relative] = data
    except (zipfile.BadZipFile, json.JSONDecodeError) as exc:
        raise VaultError(f"备份文件损坏：{archive_path}") from exc
    return manifest, payloads
