#!/usr/bin/env python3
"""Validate updated Wiki pages and record a confirmed update operation."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from vault_common import SYSTEM_PATH, VaultError, is_same_or_child, normalize_relative, parse_config_paths, safe_target
from wiki_common import append_operation, collect_pages, parse_frontmatter_text, validate_links


KINDS = ("supplement", "revision", "conflict", "stale", "merge")


def main() -> int:
    parser = argparse.ArgumentParser(description="验证并记录一次知识更新")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--kind", choices=KINDS, required=True)
    parser.add_argument("--page", action="append", required=True)
    parser.add_argument("--note", required=True)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        pages = collect_pages(safe_target(vault, layout.wiki))
        validated = []
        for raw_page in args.page:
            relative = normalize_relative(raw_page, "page")
            if not is_same_or_child(relative, layout.wiki):
                raise VaultError(f"更新页面不在 Wiki 中：{relative}")
            path = safe_target(vault, relative)
            if not path.is_file():
                raise VaultError(f"更新页面不存在：{relative}")
            text = path.read_text(encoding="utf-8")
            page_type = parse_frontmatter_text(text).get("type")
            if page_type not in {"source-summary", "concept", "topic"}:
                raise VaultError(f"页面 type 无效：{relative}")
            links = validate_links(text, pages)
            if not links["valid"]:
                raise VaultError(f"页面包含无效或歧义链接：{relative}")
            validated.append(relative)
        status = "preview"
        if args.write:
            timestamp = datetime.now(timezone.utc).isoformat()
            append_operation(
                vault / layout.system / "State" / "operations.md",
                f"[{timestamp}] update:{args.kind}",
                [f"页面：{', '.join(sorted(validated))}", f"说明：{args.note}"],
            )
            status = "recorded"
        report = {"status": status, "kind": args.kind, "pages": sorted(validated), "note": args.note}
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc)}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
