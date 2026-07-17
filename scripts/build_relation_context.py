#!/usr/bin/env python3
"""Build read-only tag suggestions and related-page candidates."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from enrichment_common import TAXONOMY_FILE, load_taxonomy, page_tags, suggest_tags
from vault_common import SYSTEM_PATH, VaultError, parse_config_paths, safe_target
from wiki_common import collect_pages, link_catalog, parse_wikilinks, resolve_link


def title_tokens(value: str) -> set[str]:
    latin = {item.casefold() for item in re.findall(r"[A-Za-z0-9][A-Za-z0-9-]{1,}", value)}
    chinese = "".join(re.findall(r"[\u4e00-\u9fff]", value))
    bigrams = {chinese[index:index + 2] for index in range(max(0, len(chinese) - 1))}
    return {item for item in latin | bigrams if item not in {"AI", "知识", "系统"}}


def candidates(page, pages, suggestions, catalog, limit):
    existing: set[str] = set()
    for target in parse_wikilinks(page.text):
        matches = resolve_link(target, catalog)
        if len(matches) == 1:
            existing.add(matches[0].relative)
    page_themes = {tag for tag in suggestions[page.relative] if tag.startswith("主题/")}
    page_tokens = title_tokens(page.title)
    ranked: list[dict] = []
    for other in pages:
        if other.relative == page.relative:
            continue
        score = 0
        reasons: list[str] = []
        if other.relative in existing:
            score += 8
            reasons.append("已有链接")
        shared = page_themes & {tag for tag in suggestions[other.relative] if tag.startswith("主题/")}
        if shared:
            score += 3 * len(shared)
            reasons.append("共同主题：" + "、".join(sorted(shared)))
        if other.title.casefold() in page.text.casefold() or page.title.casefold() in other.text.casefold():
            score += 5
            reasons.append("正文提及")
        overlap = page_tokens & title_tokens(other.title)
        if overlap:
            score += min(3, len(overlap))
            reasons.append("标题相关")
        if score:
            ranked.append({"target": other.target, "title": other.title, "score": score, "reasons": reasons})
    return sorted(ranked, key=lambda item: (-item["score"], item["target"].casefold()))[:limit]


def main() -> int:
    parser = argparse.ArgumentParser(description="只读生成标签建议和知识关系候选")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--page", action="append", dest="selected_pages")
    parser.add_argument("--limit", type=int, default=8)
    parser.add_argument("--summary", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        if args.limit < 0 or args.limit > 30:
            raise VaultError("limit 必须在 0 到 30 之间")
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        wiki_root = safe_target(vault, layout.wiki)
        taxonomy = load_taxonomy(vault / layout.system / TAXONOMY_FILE)
        pages = collect_pages(wiki_root)
        selected = set(args.selected_pages or [])
        if selected:
            unknown = selected - {page.relative for page in pages}
            if unknown:
                raise VaultError("页面不在受控 Wiki：" + ", ".join(sorted(unknown)))
            pages_to_report = [page for page in pages if page.relative in selected]
        else:
            pages_to_report = pages
        suggestions = {page.relative: suggest_tags(page, taxonomy) for page in pages}
        catalog = link_catalog(pages)
        reports = []
        for page in pages_to_report:
            reports.append({
                "page": page.relative,
                "title": page.title,
                "current_tags": page_tags(page),
                "suggested_tags": suggestions[page.relative],
                "relation_candidates": candidates(page, pages, suggestions, catalog, args.limit),
            })
        if args.summary:
            report = {
                "status": "ok",
                "pages": len(reports),
                "pages_without_tags": sum(not item["current_tags"] for item in reports),
                "relation_candidates": sum(len(item["relation_candidates"]) for item in reports),
            }
        else:
            report = {"status": "ok", "writes": False, "pages": reports}
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc)}
        code = 2
    else:
        code = 0
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
