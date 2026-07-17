#!/usr/bin/env python3
"""Read-only Schema, manager-version, and local-rule drift check."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vault_common import SYSTEM_PATH, VaultError, parse_config_paths
from versioning import MANAGER_VERSION, SCHEMA_VERSION, VERSION_FILE, config_schema, load_version, rule_hashes


def main() -> int:
    parser = argparse.ArgumentParser(description="只读检查 Vault 是否需要升级")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        schema = config_schema(vault / layout.system / "config.yaml")
        if schema > SCHEMA_VERSION:
            raise VaultError(f"Vault Schema {schema} 高于当前工具支持的 {SCHEMA_VERSION}")
        version_path = vault / layout.system / VERSION_FILE
        local_changes: list[str] = []
        missing_rules: list[str] = []
        installed_version = None
        version_schema = None
        if version_path.is_file():
            version = load_version(version_path)
            installed_version = version.get("manager_version")
            version_schema = version.get("schema_version")
            expected = version.get("rule_hashes", {})
            actual = rule_hashes(vault / layout.system / "Rules")
            for name, expected_hash in expected.items():
                if name not in actual:
                    missing_rules.append(name)
                elif actual[name] != expected_hash:
                    local_changes.append(name)
            for name in actual:
                if name not in expected:
                    local_changes.append(name)
        needs_upgrade = (
            schema < SCHEMA_VERSION
            or not version_path.is_file()
            or installed_version != MANAGER_VERSION
            or version_schema != SCHEMA_VERSION
        )
        if needs_upgrade:
            status = "upgrade-available"
        elif local_changes or missing_rules:
            status = "local-changes"
        else:
            status = "current"
        report = {
            "status": status,
            "from_schema": schema,
            "to_schema": SCHEMA_VERSION,
            "installed_manager_version": installed_version,
            "available_manager_version": MANAGER_VERSION,
            "local_rule_changes": sorted(set(local_changes)),
            "missing_rules": sorted(set(missing_rules)),
            "writes": False,
        }
        code = 0 if status == "current" else 1
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "writes": False}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        if report.get("from_schema") is not None:
            print(f"Schema：{report['from_schema']} -> {report['to_schema']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
