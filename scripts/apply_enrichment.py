#!/usr/bin/env python3
"""Preview or apply controlled tags and related-knowledge blocks."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from enrichment_common import (
    TAXONOMY_FILE,
    known_tags,
    load_taxonomy,
    normalize_tags,
    page_tags,
    relation_block,
    replace_frontmatter_tags,
    replace_frontmatter_updated,
    replace_relation_block,
)
from vault_common import SYSTEM_PATH, VaultError, parse_config_paths, safe_target
from wiki_common import atomic_write_text, collect_pages, link_catalog, resolve_link


def load_proposal(path: Path) -> list[dict]:
    if not path.is_file():
        raise VaultError(f"Proposal 不存在：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise VaultError("Proposal 不是有效 JSON") from exc
    pages = data.get("pages")
    if not isinstance(pages, list) or not pages:
        raise VaultError("Proposal 必须包含非空 pages 列表")
    return pages


def main() -> int:
    parser = argparse.ArgumentParser(description="预览或写入受控标签和知识关系")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--proposal", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        wiki_root = safe_target(vault, layout.wiki)
        taxonomy = load_taxonomy(vault / layout.system / TAXONOMY_FILE)
        allowed_tags = known_tags(taxonomy)
        allowed_relations = set(map(str, taxonomy["relation_types"]))
        minimum = int(taxonomy["min_tags_per_page"])
        maximum = int(taxonomy["max_tags_per_page"])
        pages = collect_pages(wiki_root)
        by_relative = {page.relative: page for page in pages}
        by_target = {page.target: page for page in pages}
        catalog = link_catalog(pages)
        proposals = load_proposal(args.proposal.expanduser().resolve())
        seen: set[str] = set()
        prepared: list[tuple[object, str, list[str], list[dict]]] = []
        changes: list[dict] = []
        for item in proposals:
            relative = str(item.get("page", "")).replace("\\", "/").lstrip("/")
            if relative in seen:
                raise VaultError(f"Proposal 页面重复：{relative}")
            seen.add(relative)
            page = by_relative.get(relative)
            if not page:
                raise VaultError(f"页面不在受控 Wiki：{relative}")
            tags_raw = item.get("tags")
            if not isinstance(tags_raw, list):
                raise VaultError(f"tags 必须是列表：{relative}")
            tags = normalize_tags([str(tag) for tag in tags_raw], taxonomy)
            if not minimum <= len(tags) <= maximum:
                raise VaultError(f"标签数量必须在 {minimum} 到 {maximum} 之间：{relative}")
            unknown_tags = [tag for tag in tags if tag not in allowed_tags]
            if unknown_tags:
                raise VaultError(f"标签不在词表：{', '.join(unknown_tags)}")
            if not any(tag.startswith("类型/") for tag in tags) or not any(tag.startswith("主题/") for tag in tags):
                raise VaultError(f"页面必须同时包含 类型/ 与 主题/ 标签：{relative}")
            relations_raw = item.get("relations", [])
            if not isinstance(relations_raw, list):
                raise VaultError(f"relations 必须是列表：{relative}")
            relations: list[dict] = []
            relation_keys: set[tuple[str, str]] = set()
            for relation in relations_raw:
                target = str(relation.get("target", "")).strip()
                relation_type = str(relation.get("type", "")).strip()
                if relation_type not in allowed_relations:
                    raise VaultError(f"不支持的关系类型：{relation_type}")
                matches = resolve_link(target, catalog)
                if len(matches) != 1:
                    raise VaultError(f"关系目标必须唯一存在：{target}")
                target_page = matches[0]
                if target_page.relative == relative:
                    raise VaultError(f"页面不能关联自身：{relative}")
                key = (target_page.relative, relation_type)
                if key in relation_keys:
                    continue
                relation_keys.add(key)
                relations.append({"resolved_target": target_page.target, "type": relation_type})
            content = replace_frontmatter_tags(page.text, tags)
            content = replace_relation_block(content, relation_block(relations, by_target))
            if content != page.text:
                content = replace_frontmatter_updated(content)
            prepared.append((page, content, tags, relations))
            changes.append({
                "page": relative,
                "changed": content != page.text,
                "before_tags": page_tags(page),
                "after_tags": tags,
                "relations": len(relations),
            })
        changed = [item for item in prepared if item[1] != item[0].text]
        if args.write:
            for page, content, _, _ in changed:
                atomic_write_text(page.path, content)
            if changed:
                operations = vault / layout.system / "State" / "operations.md"
                timestamp = datetime.now(timezone.utc).isoformat()
                with operations.open("a", encoding="utf-8") as handle:
                    handle.write(f"\n## {timestamp} knowledge-enrichment\n")
                    for page, _, _, _ in changed:
                        handle.write(f"- {layout.wiki}/{page.relative}\n")
            status = "updated" if changed else "unchanged"
        else:
            status = "preview"
        report = {"status": status, "writes": args.write, "changed_pages": len(changed), "pages": changes}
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
