#!/usr/bin/env python3
"""Validate and archive a confirmed query result as a Topic page."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from vault_common import SYSTEM_PATH, VaultError, normalize_relative, parse_config_paths, safe_target
from wiki_common import atomic_write_text, collect_pages, parse_frontmatter_text, validate_links, append_operation


REQUIRED_HEADINGS = ("# ", "## 分析", "## 引用资料")


def main() -> int:
    parser = argparse.ArgumentParser(description="预览或归档已确认的查询结果")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--draft", type=Path, required=True)
    parser.add_argument("--target", required=True)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        draft = args.draft.expanduser().resolve()
        if not draft.is_file():
            raise VaultError(f"查询草稿不存在：{draft}")
        content = draft.read_text(encoding="utf-8")
        metadata = parse_frontmatter_text(content)
        if metadata.get("type") != "topic":
            raise VaultError("查询草稿的 type 必须是 topic")
        if not metadata.get("query"):
            raise VaultError("查询草稿必须记录 query")
        missing_headings = [heading for heading in REQUIRED_HEADINGS if heading not in content]
        if missing_headings:
            raise VaultError(f"查询草稿缺少章节：{', '.join(missing_headings)}")
        target_name = normalize_relative(args.target, "target")
        if "/" in target_name:
            raise VaultError("target 只接受 Topics 目录下的文件名")
        if not target_name.lower().endswith(".md"):
            target_name += ".md"
        target_relative = f"{layout.wiki}/Topics/{target_name}"
        target = safe_target(vault, target_relative)
        if target.exists():
            raise VaultError(f"Topic 已存在，拒绝重复归档：{target_relative}")
        pages = collect_pages(safe_target(vault, layout.wiki))
        citations = validate_links(content, pages)
        if not citations["valid"] or citations["counts"]["valid"] == 0:
            raise VaultError("查询草稿必须至少包含一个真实且无歧义的 Wiki 引用")
        status = "preview"
        if args.write:
            atomic_write_text(target, content.rstrip() + "\n")
            timestamp = datetime.now(timezone.utc).isoformat()
            append_operation(
                vault / layout.system / "State" / "operations.md",
                f"[{timestamp}] query | {target_relative}",
                [f"问题：{metadata['query']}", f"引用数：{citations['counts']['valid']}"],
            )
            status = "created"
        report = {
            "status": status,
            "target": target_relative,
            "query": metadata["query"],
            "context_used": metadata.get("context_used", []),
            "citations": citations["counts"],
        }
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc)}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        if report.get("target"):
            print(f"目标：{report['target']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
