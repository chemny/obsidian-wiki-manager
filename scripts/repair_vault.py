#!/usr/bin/env python3
"""Preview or apply only deterministic, backup-protected Vault repairs."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from backup_common import backup_candidates, create_backup
from init_vault import file_payloads
from rebuild_index import build_content, generated_block
from vault_common import SYSTEM_PATH, VaultError, parse_config_paths, safe_target
from wiki_common import atomic_write_text


PROTECTED_MISSING = (
    "/config.yaml",
    "/version.json",
    "/State/sources.jsonl",
    "/State/triage.jsonl",
    "/State/migrations.jsonl",
)


def main() -> int:
    parser = argparse.ArgumentParser(description="预览或执行有限的确定性修复")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        payloads = file_payloads(layout)
        create: list[str] = []
        blocked: list[str] = []
        for relative in sorted(payloads, key=str.casefold):
            target = safe_target(vault, relative)
            if target.exists():
                continue
            if any(relative.endswith(suffix) for suffix in PROTECTED_MISSING):
                blocked.append(f"受保护状态文件缺失，需迁移或人工恢复：{relative}")
            else:
                create.append(relative)

        index_relative = f"{layout.wiki}/index.md"
        index_path = safe_target(vault, index_relative)
        index_update: str | None = None
        if index_path.is_file():
            current = index_path.read_text(encoding="utf-8")
            block, _ = generated_block(safe_target(vault, layout.wiki))
            try:
                proposed = build_content(current, block, adopt=False)
            except VaultError as exc:
                blocked.append(str(exc))
            else:
                if proposed != current:
                    index_update = proposed

        actions = [f"create: {relative}" for relative in create]
        if index_update is not None:
            actions.append(f"rebuild: {index_relative} controlled block")
        status = "preview"
        backup_path = args.backup.expanduser().resolve() if args.backup else None
        if args.write and actions:
            if backup_path is None:
                raise VaultError("执行修复必须提供 --backup")
            files = backup_candidates(vault, layout, "managed", backup_path)
            create_backup(vault, backup_path, files, "pre-repair")
            for relative in create:
                target = safe_target(vault, relative)
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists():
                    raise VaultError(f"修复期间目标状态变化：{relative}")
                data = payloads[relative]
                try:
                    atomic_write_text(target, data.decode("utf-8"))
                except UnicodeDecodeError as exc:
                    raise VaultError(f"不支持修复二进制系统文件：{relative}") from exc
            if index_update is not None:
                atomic_write_text(index_path, index_update)
            status = "repaired"
        elif args.write:
            status = "unchanged"
        report = {
            "status": status,
            "create": create,
            "rebuild_index": index_update is not None,
            "blocked": blocked,
            "backup": str(backup_path) if backup_path and args.write and actions else None,
        }
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "create": [], "blocked": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for item in report.get("create", []):
            print(f"- create: {item}")
        for item in report.get("blocked", []):
            print(f"- blocked: {item}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
