#!/usr/bin/env python3
"""Inspect an Obsidian Vault without modifying it."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vault_common import VaultError, inspect_vault


def main() -> int:
    parser = argparse.ArgumentParser(
        description="只读检查 Obsidian Vault 并识别可复用目录"
    )
    parser.add_argument("vault", type=Path)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    try:
        report = inspect_vault(args.vault)
    except VaultError as exc:
        if args.as_json:
            print(json.dumps({"error": str(exc)}, ensure_ascii=False, indent=2))
        else:
            print(f"错误：{exc}")
        return 2

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"Vault：{report['vault']}")
        print(f"模式：{report['mode']}")
        print(
            "Obsidian 配置："
            + ("已存在" if report["has_obsidian_config"] else "尚未生成")
        )
        for category, paths in report["candidates"].items():
            print(f"{category}: {', '.join(paths) if paths else '未识别'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
