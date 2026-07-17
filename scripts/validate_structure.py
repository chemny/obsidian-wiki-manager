#!/usr/bin/env python3
"""Validate an initialized Obsidian Wiki Manager Vault."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vault_common import validate_vault


def main() -> int:
    parser = argparse.ArgumentParser(
        description="验证 Obsidian Wiki Manager 目录和运行文件"
    )
    parser.add_argument("vault", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    report = validate_vault(args.vault)
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("验证通过" if report["valid"] else "验证失败")
        for item in report["missing"]:
            print(f"- 缺少：{item}")
        for warning in report["warnings"]:
            print(f"- 警告：{warning}")
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
