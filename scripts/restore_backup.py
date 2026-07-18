#!/usr/bin/env python3
"""Preview or restore files from a verified OWM backup."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

from backup_common import load_verified_backup
from vault_common import VaultError, safe_target


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Atomically restore the exact bytes stored in the backup."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.name}.owm-restore.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_name = handle.name
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and Path(temporary_name).exists():
            Path(temporary_name).unlink()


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
