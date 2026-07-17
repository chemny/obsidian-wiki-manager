#!/usr/bin/env python3
"""Prepare a preview-first practice-feedback worksheet from one read-only Product file."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

from report_common import write_system_report
from vault_common import (
    SYSTEM_PATH,
    VaultError,
    is_same_or_child,
    normalize_relative,
    parse_config_paths,
    parse_search_paths,
    safe_target,
)
from wiki_common import WikiPage, collect_pages


HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)
ASCII_RE = re.compile(r"[a-z0-9][a-z0-9_+.-]{1,}", re.IGNORECASE)
CHINESE_RE = re.compile(r"[\u3400-\u9fff]{2,}")
STOP_TERMS = {
    "一个", "一种", "一些", "以及", "进行", "如何", "怎么", "什么", "这个",
    "这些", "可以", "需要", "通过", "使用", "系统", "方法", "内容", "项目", "完成",
}


def title_matches(title: str, corpus: str) -> list[str]:
    matches: list[str] = []
    for term in ASCII_RE.findall(title.casefold()):
        if len(term) >= 3 and term not in {"the", "and", "with"} and term != "ai" and term in corpus:
            matches.append(term)
    candidates: list[str] = []
    for chunk in CHINESE_RE.findall(title):
        for size in range(min(8, len(chunk)), 2, -1):
            for offset in range(len(chunk) - size + 1):
                term = chunk[offset : offset + size]
                if term not in STOP_TERMS and term.casefold() in corpus:
                    candidates.append(term)
    for term in sorted(set(candidates), key=lambda item: (-len(item), item)):
        if any(term in selected or selected in term for selected in matches):
            continue
        matches.append(term)
        if len(matches) >= 6:
            break
    return matches


def related_pages(text: str, pages: list[WikiPage], limit: int) -> list[dict]:
    corpus = text.casefold()
    scored: list[dict] = []
    for page in pages:
        if page.page_type not in {"source-summary", "concept", "topic"}:
            continue
        signals: list[str] = []
        score = 0
        names = [page.title, *page.aliases]
        for name in names:
            folded = name.strip().casefold()
            if len(folded) >= 2 and folded in corpus:
                score += 60 if name == page.title else 45
                signals.append(f"名称命中：{name}")
        matched_title_terms = title_matches(page.title, corpus)
        for term in matched_title_terms:
            score += 12 if term.isascii() else min(24, len(term) * 4)
        if matched_title_terms:
            signals.append(f"标题关键词：{', '.join(matched_title_terms)}")
        tags = page.metadata.get("tags", [])
        if isinstance(tags, str):
            tags = [tags]
        if isinstance(tags, list):
            for raw_tag in tags:
                leaf = str(raw_tag).split("/", 1)[-1].strip().casefold()
                if matched_title_terms and len(leaf) >= 3 and leaf not in {"ai工具", "内容创作"} and leaf in corpus:
                    score += 4
                    signals.append(f"标签命中：{raw_tag}")
        if score:
            score += {"topic": 8, "concept": 5, "source-summary": 2}.get(page.page_type, 0)
            scored.append(
                {
                    "path": page.relative,
                    "title": page.title,
                    "type": page.page_type,
                    "score": score,
                    "signals": list(dict.fromkeys(signals)),
                }
            )
    scored.sort(key=lambda item: (-item["score"], item["path"].casefold()))
    return scored[:limit]


def report_name(stem: str) -> str:
    cleaned = re.sub(r"[\\/:*?\"<>|]", "-", stem).strip(" .-") or "未命名项目"
    return f"实践回流候选-{cleaned}.md"


def render_report(product: str, digest: str, headings: list[str], related: list[dict]) -> str:
    heading_lines = "\n".join(f"- {item}" for item in headings[:20]) or "- 未检测到 Markdown 标题"
    related_lines = "\n".join(
        f"- `20-Wiki/AI-Wiki/{item['path']}` — {item['type']}；{'; '.join(item['signals'])}"
        for item in related
    ) or "- 未发现高置信相关页面，需要人工检索。"
    return f"""# 实践回流候选

> 这是候选报告，不代表已经更新 Wiki。Products 原文件保持只读。

## 项目证据

- 文件：`{product}`
- SHA-256：`{digest}`
- 权限：只读

## 项目结构

{heading_lines}

## 可能相关的现有 Wiki 页面

{related_lines}

## AI 语义判断区

请逐条填写；没有可靠证据时不要创建候选。

| 分类 | 可复用结论 | 项目证据位置 | 建议动作 | 目标 Wiki 页面 | 适用条件 |
|---|---|---|---|---|---|
| 新增知识 | 待判断 | 待判断 | 新建或放弃 | 待判断 | 待判断 |
| 补充证据 | 待判断 | 待判断 | 更新或放弃 | 待判断 | 待判断 |
| 修正旧结论 | 待判断 | 待判断 | 修订或放弃 | 待判断 | 待判断 |
| 重复内容 | 待判断 | 待判断 | 不写入 | 待判断 | — |
| 项目个例 | 待判断 | 待判断 | 留在 Products | — | — |

## 确认清单

- [ ] 每条候选都能定位到本项目中的真实证据。
- [ ] 已检查现有 Concept 和 Topic，未制造重复页面。
- [ ] 项目临时信息、个人姓名和执行进度没有进入 Wiki。
- [ ] 修订或冲突不会静默覆盖旧结论。
- [ ] 用户已经确认允许更新列出的 Wiki 页面。

## 执行状态

- 当前状态：等待 AI 判断与用户确认
- Products 修改：无
- Wiki 修改：无
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="从指定 Products 文件准备实践回流候选报告")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--product", required=True, help="Vault 内 Products Markdown 相对路径")
    parser.add_argument("--limit", type=int, default=12)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        if args.limit < 1 or args.limit > 50:
            raise VaultError("limit 必须在 1 到 50 之间")
        vault = args.vault.expanduser().resolve()
        config = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config)
        search = parse_search_paths(config)
        if not search.product_roots:
            raise VaultError("config.yaml 未配置 search.product_roots")
        product = normalize_relative(args.product, "product")
        if not any(is_same_or_child(product, root) for root in search.product_roots):
            raise VaultError("product 必须位于 search.product_roots 中")
        if any(is_same_or_child(product, blocked) for blocked in search.excluded_roots):
            raise VaultError("product 位于 search.excluded_roots 中，禁止读取")
        product_path = safe_target(vault, product)
        if not product_path.is_file():
            raise VaultError(f"Products 文件不存在：{product}")
        if product_path.suffix.lower() != ".md":
            raise VaultError("实践回流 MVP 只接受 Markdown 文件")
        raw = product_path.read_bytes()
        text = raw.decode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()
        headings = [item.strip() for item in HEADING_RE.findall(text)]
        pages = collect_pages(safe_target(vault, layout.wiki))
        related = related_pages(text, pages, args.limit)
        content = render_report(product, digest, headings, related)
        relative_report = report_name(product_path.stem)
        target = f"{layout.system}/Reports/{relative_report}"
        existing_report = safe_target(vault, target)
        if args.write and existing_report.is_file() and existing_report.read_text(encoding="utf-8") != content:
            status, changed = "review-exists", False
        else:
            status, changed, target = write_system_report(
                vault, layout.system, relative_report, content, args.write
            )
        report = {
            "status": status,
            "product": product,
            "product_access": "read_only",
            "product_sha256": digest,
            "headings": headings[:20],
            "related_pages": related,
            "report": target,
            "writes": [target] if changed else [],
            "requires_semantic_review": True,
            "requires_confirmation_before_wiki_write": True,
            "existing_review_protected": status == "review-exists",
        }
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "writes": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        if report.get("report"):
            print(f"报告：{report['report']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
