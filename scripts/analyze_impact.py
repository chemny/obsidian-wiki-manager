#!/usr/bin/env python3
"""Read-only impact graph from a raw source to linked Wiki pages."""

from __future__ import annotations

import argparse
import json
from collections import deque
from pathlib import Path

from vault_common import SYSTEM_PATH, VaultError, normalize_relative, parse_config_paths, safe_target
from wiki_common import collect_pages, link_catalog, parse_wikilinks, resolve_link


CHANGE_TYPES = ("supplement", "revision", "conflict", "stale", "merge")


def main() -> int:
    parser = argparse.ArgumentParser(description="分析来源变化会影响哪些 Wiki 页面")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--change-type", choices=CHANGE_TYPES, default="supplement")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        source_relative = normalize_relative(args.source, "source")
        source = safe_target(vault, source_relative)
        if not source.is_file():
            raise VaultError(f"来源文件不存在：{source_relative}")
        wiki_root = safe_target(vault, layout.wiki)
        pages = collect_pages(wiki_root)
        by_relative = {page.relative: page for page in pages}
        summaries = [
            page for page in pages
            if page.page_type == "source-summary" and page.metadata.get("source_path") == source_relative
        ]
        if not summaries:
            raise VaultError(f"没有找到 source_path 为 {source_relative} 的来源摘要")
        catalog = link_catalog(pages)
        reverse: dict[str, set[str]] = {page.relative: set() for page in pages}
        for page in pages:
            for target in parse_wikilinks(page.text):
                matches = resolve_link(target, catalog)
                if len(matches) == 1:
                    reverse[matches[0].relative].add(page.relative)
        queue = deque((page.relative, 0) for page in summaries)
        distance: dict[str, int] = {}
        while queue:
            relative, depth = queue.popleft()
            if relative in distance and distance[relative] <= depth:
                continue
            distance[relative] = depth
            for linked in sorted(reverse.get(relative, ())):
                queue.append((linked, depth + 1))
        affected = [f"{layout.wiki}/{relative}" for relative in sorted(distance, key=lambda item: (distance[item], item.casefold()))]
        report = {
            "status": "ok",
            "source": source_relative,
            "change_type": args.change_type,
            "affected": affected,
            "levels": {f"{layout.wiki}/{key}": value for key, value in distance.items()},
            "requires_confirmation": args.change_type in {"revision", "conflict", "stale", "merge"},
        }
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "affected": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for item in report.get("affected", []):
            print(f"- {item}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
