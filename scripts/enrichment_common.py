#!/usr/bin/env python3
"""Shared tag taxonomy and controlled-relation helpers."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from vault_common import VaultError
from wiki_common import WikiPage


TAXONOMY_FILE = "tag-taxonomy.json"
RELATIONS_START = "<!-- OWM:RELATIONS:START -->"
RELATIONS_END = "<!-- OWM:RELATIONS:END -->"


def load_taxonomy(path: Path) -> dict:
    if not path.is_file():
        raise VaultError(f"缺少标签词表：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise VaultError(f"标签词表不是有效 JSON：{path}") from exc
    required = {"min_tags_per_page", "max_tags_per_page", "type_tags", "theme_tags", "relation_types"}
    if not required.issubset(data):
        raise VaultError("标签词表缺少必要字段")
    return data


def known_tags(taxonomy: dict) -> set[str]:
    return {
        *map(str, taxonomy["type_tags"].values()),
        *(str(item["name"]) for item in taxonomy["theme_tags"]),
    }


def page_tags(page: WikiPage) -> list[str]:
    raw = page.metadata.get("tags", [])
    if isinstance(raw, str):
        return [raw] if raw else []
    if isinstance(raw, list):
        return [str(item) for item in raw if str(item).strip()]
    return []


def normalize_tags(tags: list[str], taxonomy: dict) -> list[str]:
    aliases = {str(key): str(value) for key, value in taxonomy.get("aliases", {}).items()}
    normalized: list[str] = []
    for tag in tags:
        selected = aliases.get(str(tag).strip(), str(tag).strip())
        if selected and selected not in normalized:
            normalized.append(selected)
    return normalized


def suggest_tags(page: WikiPage, taxonomy: dict) -> list[str]:
    selected: list[str] = []
    type_tag = taxonomy["type_tags"].get(page.page_type)
    if type_tag:
        selected.append(str(type_tag))
    corpus = f"{page.title}\n{page.text}".casefold()
    scored: list[tuple[int, str]] = []
    for item in taxonomy["theme_tags"]:
        name = str(item["name"])
        score = sum(corpus.count(str(keyword).casefold()) for keyword in item.get("keywords", []) if keyword)
        if score:
            scored.append((score, name))
    scored.sort(key=lambda item: (-item[0], item[1]))
    selected.extend(name for _, name in scored[:3] if name not in selected)
    if not any(tag.startswith("主题/") for tag in selected):
        selected.append(str(taxonomy.get("fallback_theme", "主题/综合")))
    return selected[: int(taxonomy["max_tags_per_page"])]


def relation_block(relations: list[dict], pages_by_target: dict[str, WikiPage]) -> str:
    lines = [RELATIONS_START, "", "## 相关知识", ""]
    for relation in relations:
        page = pages_by_target[relation["resolved_target"]]
        lines.append(f"- [[{page.target}|{page.title}]] — {relation['type']}")
    lines.extend(["", RELATIONS_END])
    return "\n".join(lines)


def replace_relation_block(text: str, block: str) -> str:
    starts = text.count(RELATIONS_START)
    ends = text.count(RELATIONS_END)
    if starts != ends or starts > 1:
        raise VaultError("关系受控区块标记不完整或重复")
    if starts:
        before, remainder = text.split(RELATIONS_START, 1)
        _, after = remainder.split(RELATIONS_END, 1)
        return (before.rstrip() + "\n\n" + block + after).rstrip() + "\n"
    return text.rstrip() + "\n\n" + block + "\n"


def replace_frontmatter_tags(text: str, tags: list[str]) -> str:
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.DOTALL)
    if not match:
        raise VaultError("页面缺少 frontmatter，不能受控更新标签")
    lines = match.group(1).splitlines()
    output: list[str] = []
    index = 0
    inserted = False
    while index < len(lines):
        line = lines[index]
        if re.match(r"^tags\s*:", line):
            if not inserted:
                output.append("tags:")
                output.extend(f"  - {json.dumps(tag, ensure_ascii=False)}" for tag in tags)
                inserted = True
            index += 1
            while index < len(lines) and (lines[index].startswith(" ") or not lines[index].strip()):
                index += 1
            continue
        output.append(line)
        index += 1
    if not inserted:
        insertion = next((i + 1 for i, line in enumerate(output) if line.startswith("type:")), len(output))
        output[insertion:insertion] = ["tags:", *(f"  - {json.dumps(tag, ensure_ascii=False)}" for tag in tags)]
    body = text[match.end():]
    return "---\n" + "\n".join(output).rstrip() + "\n---\n\n" + body.lstrip("\n")


def replace_frontmatter_updated(text: str) -> str:
    today = datetime.now(timezone.utc).date().isoformat()
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.DOTALL)
    if not match:
        raise VaultError("页面缺少 frontmatter，不能更新时间")
    lines = match.group(1).splitlines()
    for index, line in enumerate(lines):
        if line.startswith("updated:"):
            lines[index] = f"updated: {today}"
            break
    else:
        insertion = next((i + 1 for i, line in enumerate(lines) if line.startswith("created:")), len(lines))
        lines.insert(insertion, f"updated: {today}")
    body = text[match.end():]
    return "---\n" + "\n".join(lines).rstrip() + "\n---\n\n" + body.lstrip("\n")
