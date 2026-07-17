#!/usr/bin/env python3
"""Read-only local lexical search across the AI Wiki."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

from vault_common import (
    SYSTEM_PATH,
    VaultError,
    is_same_or_child,
    parse_config_paths,
    parse_search_paths,
    safe_target,
)
from wiki_common import WikiPage, page_from_path


SCOPE_WEIGHT = {"Topics": 9, "Concepts": 6, "Sources": 3}
QUERY_STOP_TERMS = {"与", "和", "及", "的", "怎么", "如何", "什么", "哪些", "一下"}


def terms(query: str) -> list[str]:
    found = re.findall(r"[A-Za-z0-9_+-]+|[\u3400-\u9fff]+", query.casefold())
    selected = [item for item in found if item and item not in QUERY_STOP_TERMS]
    if len(selected) > 1:
        selected = [item for item in selected if item != "ai"]
    return list(dict.fromkeys(selected))


def matched_terms(page: WikiPage, query_terms: list[str]) -> list[str]:
    corpus = "\n".join((page.title, *page.aliases, page.text)).casefold()
    return [term for term in query_terms if term in corpus]


def route_roots(layout, search_paths, scope: str) -> list[tuple[str, str, str, int]]:
    roots = [(layout.wiki, "managed", "AI-Wiki", 2)]
    roots.extend(
        (item, "readonly", Path(item).name, 0)
        for item in search_paths.additional_roots
        if item != layout.wiki
    )
    if scope in {"products", "all"}:
        roots.extend(
            (item, "readonly", f"Products：{Path(item).name}", 0)
            for item in search_paths.product_roots
        )
    if scope in {"feishu", "all"}:
        roots.extend(
            (item, "readonly", f"飞书只读：{Path(item).name}", 0)
            for item in search_paths.feishu_roots
        )
    return list(dict.fromkeys(roots))


def score_page(
    page: WikiPage,
    query: str,
    query_terms: list[str],
    indexed: set[str],
    base_score: int,
) -> tuple[int, str]:
    folded_query = query.casefold()
    title = page.title.casefold()
    aliases = [alias.casefold() for alias in page.aliases]
    body = page.text.casefold()
    score = base_score + SCOPE_WEIGHT.get(Path(page.relative).parts[0], 0)
    if page.target in indexed:
        score += 2
    if folded_query == title:
        score += 120
    elif folded_query in title:
        score += 70
    if folded_query in aliases:
        score += 95
    elif any(folded_query in alias for alias in aliases):
        score += 55
    if folded_query in body:
        score += 30
    for term in query_terms:
        score += title.count(term) * 16
        score += sum(alias.count(term) * 12 for alias in aliases)
        score += min(body.count(term), 5) * 3
    position = body.find(folded_query)
    if position < 0 and query_terms:
        positions = [body.find(term) for term in query_terms if body.find(term) >= 0]
        position = min(positions) if positions else 0
    start = max(0, position - 50)
    snippet = re.sub(r"\s+", " ", page.text[start : start + 180]).strip()
    return score, snippet


def collect_search_pages(
    vault: Path, root_relative: str, excluded_roots: tuple[str, ...]
) -> list[WikiPage]:
    root = safe_target(vault, root_relative)
    if not root.is_dir():
        return []
    excluded = [safe_target(vault, item) for item in excluded_roots]
    pages: list[WikiPage] = []
    for current, directories, files in os.walk(root, followlinks=False):
        current_path = Path(current)
        directories[:] = sorted(
            (
                name
                for name in directories
                if not name.startswith(".")
                and not any(
                    is_same_or_child(
                        (current_path / name).relative_to(vault).as_posix(), blocked
                    )
                    for blocked in excluded_roots
                )
            ),
            key=str.casefold,
        )
        for name in sorted(files, key=str.casefold):
            path = current_path / name
            if path.suffix.lower() != ".md" or path.name == "index.md":
                continue
            if any(path == blocked or blocked in path.parents for blocked in excluded):
                continue
            pages.append(page_from_path(path, root))
    return pages


def main() -> int:
    parser = argparse.ArgumentParser(description="只读搜索 Wiki 标题、别名和正文")
    parser.add_argument("vault", type=Path)
    parser.add_argument("query")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument(
        "--scope",
        choices=("default", "products", "feishu", "all"),
        default="default",
        help="按任务扩大只读搜索范围；默认不搜索 Products 或飞书",
    )
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        query = args.query.strip()
        if not query:
            raise VaultError("查询词不能为空")
        if args.limit < 1 or args.limit > 100:
            raise VaultError("limit 必须在 1 到 100 之间")
        vault = args.vault.expanduser().resolve()
        config = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config)
        search_paths = parse_search_paths(config)
        wiki_root = safe_target(vault, layout.wiki)
        index = wiki_root / "index.md"
        index_text = index.read_text(encoding="utf-8") if index.is_file() else ""
        indexed = set(re.findall(r"\[\[([^\]|#]+)", index_text))
        scored = []
        query_terms = terms(query)
        roots = route_roots(layout, search_paths, args.scope)
        searched_roots = []
        skipped_roots = []
        seen_files: set[Path] = set()
        for root_relative, access, label, base_score in roots:
            root = safe_target(vault, root_relative)
            if not root.is_dir():
                skipped_roots.append({"path": root_relative, "reason": "missing"})
                continue
            searched_roots.append({"path": root_relative, "access": access, "label": label})
            pages = collect_search_pages(vault, root_relative, search_paths.excluded_roots)
            for page in pages:
                resolved = page.path.resolve()
                if resolved in seen_files:
                    continue
                seen_files.add(resolved)
                page_index = indexed if access == "managed" else set()
                matched = matched_terms(page, query_terms)
                required_matches = 1 if len(query_terms) <= 1 else 2
                if len(matched) < required_matches:
                    continue
                score, snippet = score_page(page, query, query_terms, page_index, base_score)
                threshold = base_score + SCOPE_WEIGHT.get(Path(page.relative).parts[0], 0)
                if page.target in page_index:
                    threshold += 2
                if score <= threshold:
                    continue
                scored.append(
                    {
                        "path": f"{root_relative}/{page.relative}",
                        "type": page.page_type,
                        "title": page.title,
                        "score": score,
                        "snippet": snippet,
                        "access": access,
                        "root": root_relative,
                        "label": label,
                        "matched_terms": matched,
                    }
                )
        scored.sort(key=lambda item: (-item["score"], item["path"].casefold()))
        report = {
            "status": "ok",
            "query": query,
            "scope": args.scope,
            "count": min(len(scored), args.limit),
            "searched_roots": searched_roots,
            "excluded_roots": list(search_paths.excluded_roots),
            "skipped_roots": skipped_roots,
            "results": scored[: args.limit],
        }
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "results": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for item in report.get("results", []):
            print(f"- {item['score']:>3} {item['path']} — {item['title']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
