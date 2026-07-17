#!/usr/bin/env python3
"""Preview or migrate a managed Schema 1 Vault to Schema 2."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from backup_common import backup_candidates, create_backup
from vault_common import REFERENCE_ROOT, SYSTEM_PATH, VaultError, parse_config_paths
from versioning import (
    MANAGER_VERSION,
    MIGRATIONS_FILE,
    SCHEMA_VERSION,
    VERSION_FILE,
    config_schema,
    replace_schema,
    rule_hashes,
    version_payload,
)
from wiki_common import atomic_write_text


def main() -> int:
    parser = argparse.ArgumentParser(description="预览或执行受控 Vault Schema 迁移")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--backup", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        config_path = vault / layout.system / "config.yaml"
        schema = config_schema(config_path)
        if schema == SCHEMA_VERSION and (vault / layout.system / VERSION_FILE).is_file():
            report = {"status": "unchanged", "from_schema": schema, "to_schema": SCHEMA_VERSION, "actions": [], "backup": None}
            code = 0
        else:
            if schema != 1 or SCHEMA_VERSION != 2:
                raise VaultError(f"当前只支持 Schema 1 -> 2，检测到 {schema} -> {SCHEMA_VERSION}")
            migration_rule = vault / layout.system / "Rules" / "migration.md"
            version_path = vault / layout.system / VERSION_FILE
            migrations_path = vault / layout.system / MIGRATIONS_FILE
            actions = [
                f"update: {layout.system}/config.yaml schema_version 1 -> 2",
                f"create: {layout.system}/{VERSION_FILE}",
                f"create_or_append: {layout.system}/{MIGRATIONS_FILE}",
            ]
            if not migration_rule.exists():
                actions.append(f"create: {layout.system}/Rules/migration.md")
            elif not migration_rule.is_file():
                raise VaultError("migration.md 的目标路径不是文件")
            report = {
                "status": "preview",
                "from_schema": schema,
                "to_schema": SCHEMA_VERSION,
                "actions": actions,
                "backup": str(args.backup.expanduser().resolve()),
            }
            if args.write:
                backup_path = args.backup.expanduser().resolve()
                files = backup_candidates(vault, layout, "managed", backup_path)
                create_backup(vault, backup_path, files, "migration-pre-schema-2")
                if not migration_rule.exists():
                    atomic_write_text(migration_rule, (REFERENCE_ROOT / "migration.md").read_text(encoding="utf-8"))
                atomic_write_text(config_path, replace_schema(config_path.read_text(encoding="utf-8")))
                hashes = rule_hashes(vault / layout.system / "Rules")
                atomic_write_text(version_path, version_payload(hashes).decode("utf-8"))
                timestamp = datetime.now(timezone.utc).isoformat()
                migrations_path.parent.mkdir(parents=True, exist_ok=True)
                existing = migrations_path.read_text(encoding="utf-8") if migrations_path.is_file() else ""
                entry = {
                    "migrated_at": timestamp,
                    "from_schema": 1,
                    "to_schema": 2,
                    "manager_version": MANAGER_VERSION,
                    "backup": str(backup_path),
                }
                atomic_write_text(migrations_path, existing + json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
                report["status"] = "migrated"
            code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "actions": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for action in report.get("actions", []):
            print(f"- {action}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
