#!/usr/bin/env python3
"""Preview or restore files from a verified OWM backup."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from backup_common import load_verified_backup
from vault_common import VaultError, safe_target
from wiki_common import atomic_write_text


def atomic_write_bytes(path: Path, data: bytes) -> None:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.owm-restore.tmp")
        if temporary.exists():
            raise VaultError(f"恢复临时文件已存在：{temporary}")
        try:
            temporary.write_bytes(data)
            temporary.replace(path)
        finally:
            if temporary.exists():
                temporary.unlink()
    else:
        atomic_write_text(path, text)


def main() -> int:
    parser = argparse.ArgumentParser(description="校验并预览或恢复 OWM 备份")
    parser.add_argument("vault", type=Path)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        if not vault.is_dir():
            raise VaultError(f"Vault 不存在：{vault}")
        manifest, payloads = load_verified_backup(args.backup.expanduser().resolve())
        actions = []
        targets: dict[str, Path] = {}
        for relative, data in payloads.items():
            target = safe_target(vault, relative)
            if ".obsidian" in Path(relative).parts:
                raise VaultError(f"备份不允许恢复 .obsidian：{relative}")
            targets[relative] = target
            if not target.exists():
                action = "create"
            elif not target.is_file():
                raise VaultError(f"恢复目标不是文件：{relative}")
            elif target.read_bytes() == data:
                action = "unchanged"
            else:
                action = "overwrite"
            actions.append({"path": relative, "action": action})
        status = "preview"
        if args.write:
            for relative in sorted(payloads, key=str.casefold):
                atomic_write_bytes(targets[relative], payloads[relative])
            status = "restored"
        report = {
            "status": status,
            "backup": str(args.backup.expanduser().resolve()),
            "scope": manifest.get("scope"),
            "actions": actions,
            "deleted": 0,
        }
        code = 0
    except (VaultError, OSError) as exc:
        report = {"status": "error", "error": str(exc), "actions": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for item in report.get("actions", []):
            print(f"- {item['action']}: {item['path']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
