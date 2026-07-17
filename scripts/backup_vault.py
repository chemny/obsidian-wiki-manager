#!/usr/bin/env python3
"""Preview or create a checksum-verified Vault backup."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from backup_common import backup_candidates, create_backup
from vault_common import SYSTEM_PATH, VaultError, parse_config_paths


def default_output(vault: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return vault.parent / f"{vault.name}-backups" / f"{vault.name}-{stamp}.zip"


def main() -> int:
    parser = argparse.ArgumentParser(description="预览或创建带哈希清单的 Vault 备份")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--scope", choices=("managed", "full"), default="managed")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        output = (args.output or default_output(vault)).expanduser().resolve()
        files = backup_candidates(vault, layout, args.scope, output)
        report = {
            "status": "preview",
            "output": str(output),
            "scope": args.scope,
            "files": len(files),
            "paths": [path.relative_to(vault).as_posix() for path in files],
        }
        if args.write:
            report.update(create_backup(vault, output, files, args.scope))
            report["status"] = "created"
        code = 0
    except (VaultError, OSError) as exc:
        report = {"status": "error", "error": str(exc)}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        if report.get("output"):
            print(f"备份：{report['output']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
