#!/usr/bin/env python3
"""Summarize evidence-backed Topic candidates without creating Topics."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from build_relation_context import candidates as relation_candidates
from enrichment_common import TAXONOMY_FILE, load_taxonomy, page_tags, suggest_tags
from report_common import write_system_report
from vault_common import SYSTEM_PATH, VaultError, parse_config_paths, safe_target
from wiki_common import collect_pages, link_catalog


def build_candidates(vault: Path, min_pages: int, strong_score: int) -> tuple[list[dict], list[dict]]:
    layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
    wiki_root = safe_target(vault, layout.wiki)
    pages = collect_pages(wiki_root)
    evidence_pages = [page for page in pages if page.page_type != "topic"]
    taxonomy = load_taxonomy(vault / layout.system / TAXONOMY_FILE)
    suggestions = {page.relative: suggest_tags(page, taxonomy) for page in evidence_pages}
    catalog = link_catalog(evidence_pages)
    pair_scores: dict[tuple[str, str], int] = {}
    for page in evidence_pages:
        for relation in relation_candidates(page, evidence_pages, suggestions, catalog, 30):
            key = tuple(sorted((page.relative, f"{relation['target']}.md")))
            pair_scores[key] = max(pair_scores.get(key, 0), relation["score"])
    themes: dict[str, list] = {}
    for page in pages:
        for tag in page_tags(page):
            if tag.startswith("主题/"):
                themes.setdefault(tag, []).append(page)
    output = []
    covered = []
    for theme, related in themes.items():
        existing_topics = [page for page in related if page.page_type == "topic"]
        if existing_topics:
            covered.append({
                "theme": theme,
                "topics": [
                    {"title": page.title, "path": page.target}
                    for page in existing_topics
                ],
            })
            continue
        related = [page for page in related if page.page_type != "topic"]
        concepts = [page for page in related if page.page_type == "concept"]
        sources = [page for page in related if page.page_type == "source-summary"]
        if len(related) < min_pages or not concepts or not sources:
            continue
        relatives = {page.relative for page in related}
        strong = [
            {"a": first, "b": second, "score": score}
            for (first, second), score in pair_scores.items()
            if first in relatives and second in relatives and score >= strong_score
        ]
        score = len(related) * 2 + len(concepts) * 3 + len(sources) * 2 + len(strong) * 5
        output.append({
            "title": theme.removeprefix("主题/"),
            "theme": theme,
            "score": score,
            "page_count": len(related),
            "concepts": [{"title": page.title, "path": page.target} for page in concepts],
            "sources": [{"title": page.title, "path": page.target} for page in sources],
            "strong_relations": sorted(strong, key=lambda item: -item["score"]),
        })
    return (
        sorted(output, key=lambda item: (-item["score"], item["title"])),
        sorted(covered, key=lambda item: item["theme"]),
    )


def render_markdown(items: list[dict], covered: list[dict]) -> str:
    lines = [
        "---",
        "title: 专题候选",
        "type: system-report",
        f"updated: {date.today().isoformat()}",
        "tags: [系统报告, 专题候选]",
        "---",
        "",
        "# 专题候选",
        "",
        "> 本页只列出候选，不代表已经批准创建 Topic。正式写入前必须检查问题定义、证据范围和重复专题。",
        "",
    ]
    if covered:
        lines.extend(["## 已有正式专题覆盖", ""])
        for item in covered:
            links = "、".join(
                f"[[{topic['path']}|{topic['title']}]]" for topic in item["topics"]
            )
            lines.append(f"- {item['theme']}：{links}")
        lines.extend(["", "## 仍待判断的候选", ""])
    if not items:
        lines.extend(["当前没有满足最低证据条件的专题候选。", ""])
        return "\n".join(lines)
    for index, item in enumerate(items, start=1):
        lines.extend([
            f"## {index}. {item['title']}",
            "",
            f"- 候选分：{item['score']}",
            f"- 关联页面：{item['page_count']}",
            f"- 概念：{len(item['concepts'])}",
            f"- 来源摘要：{len(item['sources'])}",
            f"- 强关系：{len(item['strong_relations'])}",
            "",
            "### 概念证据",
            "",
        ])
        lines.extend(f"- [[{entry['path']}|{entry['title']}]]" for entry in item["concepts"])
        lines.extend(["", "### 来源证据", ""])
        lines.extend(f"- [[{entry['path']}|{entry['title']}]]" for entry in item["sources"])
        lines.extend(["", "### 创建前判断", "", "- [ ] 是否围绕一个明确问题，而不只是宽泛标签？", "- [ ] 是否与已有专题重复？", "- [ ] 证据是否足以支持稳定结论？", ""])
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="生成专题候选；默认只预览，不创建 Topic")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--min-pages", type=int, default=3)
    parser.add_argument("--strong-score", type=int, default=15)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        if not 2 <= args.min_pages <= 100:
            raise VaultError("min-pages 必须在 2 到 100 之间")
        if not 1 <= args.strong_score <= 100:
            raise VaultError("strong-score 必须在 1 到 100 之间")
        if not 1 <= args.limit <= 100:
            raise VaultError("limit 必须在 1 到 100 之间")
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        items, covered = build_candidates(vault, args.min_pages, args.strong_score)
        items = items[: args.limit]
        markdown = render_markdown(items, covered)
        state, writes, output = write_system_report(
            vault, layout.system, "专题候选.md", markdown, args.write
        )
        report = {
            "status": state,
            "writes": writes,
            "output": output,
            "count": len(items),
            "covered_count": len(covered),
            "covered_themes": covered,
            "candidates": items,
        }
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "writes": False, "candidates": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        print(f"候选：{report.get('count', 0)}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
