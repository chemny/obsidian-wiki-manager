#!/usr/bin/env python3
"""Build a read-only knowledge coverage map, with explicit report writing."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from datetime import date
from pathlib import Path

from report_common import write_system_report
from search_wiki import collect_search_pages
from vault_common import (
    SYSTEM_PATH,
    VaultError,
    parse_config_paths,
    parse_search_paths,
    safe_target,
)
from wiki_common import collect_pages


SCRIPT_ROOT = Path(__file__).resolve().parent


def run_json(name: str, vault: Path, *arguments: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(SCRIPT_ROOT / name), str(vault), *arguments, "--json"],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode not in (0, 1):
        raise VaultError(result.stdout.strip() or result.stderr.strip())
    return json.loads(result.stdout)


def count_tree(root: Path) -> dict[str, int]:
    files = [
        path
        for path in root.rglob("*")
        if path.is_file()
        and not any(part.startswith(".") for part in path.relative_to(root).parts)
        and not (
            root.name == SYSTEM_PATH
            and path.relative_to(root).parts[0] == "Reports"
        )
    ]
    return {
        "files": len(files),
        "markdown": sum(path.suffix.lower() == ".md" for path in files),
    }


def unique_search_count(vault: Path, roots: tuple[str, ...], excluded: tuple[str, ...]) -> int:
    seen = set()
    for root in roots:
        for page in collect_search_pages(vault, root, excluded):
            seen.add(page.path.resolve())
    return len(seen)


def render_markdown(report: dict) -> str:
    queue = report["queue"]
    wiki = report["wiki"]
    search = report["search_coverage"]
    lines = [
        "---",
        "title: 知识覆盖报告",
        "type: system-report",
        f"updated: {report['generated_on']}",
        "tags: [系统报告, 知识覆盖]",
        "---",
        "",
        "# 知识覆盖报告",
        "",
        "> 由 Obsidian Wiki Manager 生成。报告只描述覆盖范围，不代表内容质量已经通过人工确认。",
        "",
        "## 核心状态",
        "",
        f"- 来源摘要：{wiki['source_summaries']}",
        f"- 概念：{wiki['concepts']}",
        f"- 专题：{wiki['topics']}",
        f"- 待判断资料：{queue['pending']}",
        f"- 需要关注：{queue['needs_attention']}",
        f"- 默认可搜索页面：{search['default_pages']}",
        f"- Products 按需页面：{search['product_pages']}",
        f"- 飞书按需只读页面：{search['feishu_pages']}",
        "",
        "## 一级目录分布",
        "",
        "| 目录 | 全部文件 | Markdown |",
        "|---|---:|---:|",
    ]
    for item in report["top_level"]:
        lines.append(f"| `{item['path']}` | {item['files']} | {item['markdown']} |")
    lines.extend(["", "## 当前缺口", ""])
    for gap in report["gaps"]:
        lines.append(f"- {gap}")
    lines.extend([
        "",
        "## 搜索边界",
        "",
        "- 默认查询：AI-Wiki 与 `search.additional_roots`。",
        "- 产品查询：默认范围加 `search.product_roots`。",
        "- 飞书查询：默认范围加 `search.feishu_roots`，始终只读。",
        "- `search.excluded_roots` 在所有查询模式下都禁止进入。",
        "",
    ])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成知识覆盖地图；默认只预览")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        config = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config)
        search_paths = parse_search_paths(config)
        status = run_json("wiki_status.py", vault, "--limit", "0")
        lint = run_json("lint_wiki.py", vault, "--scope", "all")
        pages = collect_pages(safe_target(vault, layout.wiki))
        page_counts = Counter(page.page_type or "unknown" for page in pages)
        top_level = []
        for child in sorted(vault.iterdir(), key=lambda item: item.name.casefold()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            top_level.append({"path": child.name, **count_tree(child)})
        default_roots = tuple(dict.fromkeys((layout.wiki, *search_paths.additional_roots)))
        products = tuple(dict.fromkeys(search_paths.product_roots))
        feishu = tuple(dict.fromkeys(search_paths.feishu_roots))
        coverage = {
            "default_pages": unique_search_count(vault, default_roots, search_paths.excluded_roots),
            "product_pages": unique_search_count(vault, products, search_paths.excluded_roots),
            "feishu_pages": unique_search_count(vault, feishu, search_paths.excluded_roots),
        }
        gaps = []
        if page_counts["topic"] == 0:
            gaps.append("AI-Wiki 尚无正式专题，当前知识主要停留在来源摘要和概念层。")
        if status["queue"]["pending"]:
            gaps.append(f"仍有 {status['queue']['pending']} 份资料等待判断。")
        if not products:
            gaps.append("尚未配置 Products 按需查询范围。")
        if not feishu:
            gaps.append("尚未配置飞书按需只读查询范围。")
        if lint.get("count", 0):
            gaps.append(f"全库体检仍有 {lint['count']} 个问题，其中 High {lint['counts']['High']} 个。")
        if not gaps:
            gaps.append("当前未发现结构性覆盖缺口；继续关注内容质量和时效。")
        report = {
            "generated_on": date.today().isoformat(),
            "writes": False,
            "queue": status["queue"],
            "wiki": {
                "source_summaries": page_counts["source-summary"],
                "concepts": page_counts["concept"],
                "topics": page_counts["topic"],
                "unknown": page_counts["unknown"],
            },
            "top_level": top_level,
            "search_coverage": coverage,
            "lint": {"status": lint["status"], "count": lint.get("count", 0), "counts": lint.get("counts", {})},
            "gaps": gaps,
        }
        markdown = render_markdown(report)
        state, writes, output = write_system_report(
            vault, layout.system, "知识覆盖报告.md", markdown, args.write
        )
        report.update({"status": state, "writes": writes, "output": output})
        code = 0
    except (VaultError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "writes": False}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        if report.get("output"):
            print(f"报告：{report['output']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
