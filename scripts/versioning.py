#!/usr/bin/env python3
"""Version and rule-manifest helpers for managed Vaults."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from vault_common import RULE_FILES, VaultError


MANAGER_VERSION = "1.4.0"
SCHEMA_VERSION = 2
VERSION_FILE = "version.json"
MIGRATIONS_FILE = "State/migrations.jsonl"


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def config_schema(path: Path) -> int:
    if not path.is_file():
        raise VaultError(f"缺少配置：{path}")
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        if raw_line.startswith("schema_version:"):
            value = raw_line.split(":", 1)[1].strip()
            try:
                return int(value)
            except ValueError as exc:
                raise VaultError(f"schema_version 不是整数：{value}") from exc
    raise VaultError("config.yaml 缺少 schema_version")


def rule_hashes(rule_root: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for name in RULE_FILES:
        path = rule_root / name
        if path.is_file():
            hashes[name] = sha256_bytes(path.read_bytes())
    return hashes


def version_payload(hashes: dict[str, str]) -> bytes:
    data = {
        "manager": "obsidian-wiki-manager",
        "manager_version": MANAGER_VERSION,
        "schema_version": SCHEMA_VERSION,
        "rule_hashes": dict(sorted(hashes.items())),
    }
    return (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def load_version(path: Path) -> dict:
    if not path.is_file():
        raise VaultError(f"缺少版本文件：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise VaultError(f"版本文件不是有效 JSON：{path}") from exc
    if data.get("manager") != "obsidian-wiki-manager":
        raise VaultError("版本文件 manager 不匹配")
    if not isinstance(data.get("rule_hashes"), dict):
        raise VaultError("版本文件缺少 rule_hashes")
    return data


def replace_schema(content: str, target: int = SCHEMA_VERSION) -> str:
    lines = content.splitlines()
    replaced = False
    for index, line in enumerate(lines):
        if line.startswith("schema_version:"):
            lines[index] = f"schema_version: {target}"
            replaced = True
            break
    if not replaced:
        raise VaultError("config.yaml 缺少 schema_version")
    return "\n".join(lines).rstrip() + "\n"
