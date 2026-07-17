#!/usr/bin/env python3
"""Validate Obsidian Wikilink citations in a Markdown file."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vault_common import SYSTEM_PATH, VaultError, normalize_relative, parse_config_paths, safe_target
from wiki_common import collect_pages, validate_links


def main() -> int:
    parser = argparse.ArgumentParser(description="验证 Markdown 中引用的 Wiki 页面")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--file", required=True)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        relative = normalize_relative(args.file, "file")
        source = safe_target(vault, relative)
        if not source.is_file():
            raise VaultError(f"待校验文件不存在：{relative}")
        pages = collect_pages(safe_target(vault, layout.wiki))
        report = validate_links(source.read_text(encoding="utf-8"), pages)
        report.update({"status": "valid" if report["valid"] else "invalid", "file": relative})
        code = 0 if report["valid"] else 1
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "valid": False, "counts": {}}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for item in report.get("items", []):
            print(f"- {item['status']}: {item['target']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
