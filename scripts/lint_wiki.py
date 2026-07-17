#!/usr/bin/env python3
"""Read-only, severity-graded health check for an Obsidian AI Wiki."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from source_state import sha256_file
from search_wiki import collect_search_pages
from enrichment_common import (
    RELATIONS_END,
    RELATIONS_START,
    known_tags,
    load_taxonomy,
    normalize_tags,
    page_tags,
)
from vault_common import (
    RULE_FILES,
    SYSTEM_PATH,
    TAG_TAXONOMY_FILE,
    VaultError,
    is_same_or_child,
    parse_config_paths,
    parse_search_paths,
    safe_target,
)
from wiki_common import collect_pages, link_catalog, parse_wikilinks, resolve_link, validate_links
from versioning import SCHEMA_VERSION, VERSION_FILE, config_schema, load_version, rule_hashes


SEVERITY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
TEMPLATE_MARKERS = ("YYYY-MM-DD", "# 概念名称", "# 专题标题", "# 来源标题")
SYSTEM_ISSUE_CODES = {
    "adapter-missing",
    "adapter-path-drift",
    "rule-missing",
    "version-missing",
    "version-invalid",
    "schema-version-drift",
    "rule-drift",
    "migration-state-missing",
    "triage-state-missing",
    "tag-taxonomy-missing",
}


def issue(
    issues: list[dict],
    severity: str,
    code: str,
    path: str,
    evidence: str,
    *details: str,
) -> None:
    if len(details) == 1:
        impact, suggestion = "影响知识库的可追溯性或可维护性", details[0]
    elif len(details) == 2:
        impact, suggestion = details
    else:
        raise TypeError("issue requires suggestion, with optional impact")
    issues.append(
        {
            "severity": severity,
            "code": code,
            "path": path,
            "evidence": evidence,
            "impact": impact,
            "suggestion": suggestion,
        }
    )


def markdown_report(report: dict) -> str:
    lines = [
        "# Wiki 体检报告",
        "",
        f"检查范围：{report.get('scope', 'all')}",
        f"问题总数：{report['count']}",
        "",
    ]
    for severity in SEVERITY_ORDER:
        lines.extend([f"## {severity}", ""])
        selected = [item for item in report["issues"] if item["severity"] == severity]
        if not selected:
            lines.append("- 无")
        for item in selected:
            lines.append(f"- **{item['code']}** `{item['path']}`：{item['evidence']}。建议：{item['suggestion']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def legacy_checks(vault: Path, roots: tuple[str, ...], excluded: tuple[str, ...]) -> tuple[list[dict], list[str]]:
    issues: list[dict] = []
    scanned: list[str] = []
    names: dict[str, list[str]] = defaultdict(list)

    for root_relative in roots:
        root = safe_target(vault, root_relative)
        if not root.is_dir():
            issue(
                issues,
                "Low",
                "legacy-root-missing",
                root_relative,
                "配置的历史只读目录不存在",
                "确认目录是否更名，再更新搜索配置",
            )
            continue
        scanned.append(root_relative)
        pages = collect_search_pages(vault, root_relative, excluded)
        for page in pages:
            full_relative = f"{root_relative}/{page.relative}"
            body = re.sub(r"---.*?---", "", page.text, count=1, flags=re.DOTALL)
            if len(re.sub(r"\s+", "", body)) < 8:
                issue(
                    issues,
                    "Low",
                    "legacy-empty-page",
                    full_relative,
                    "历史页面几乎没有正文",
                    "人工确认是否需要保留；体检不会自动删除",
                )
            for name in (page.title, *page.aliases):
                normalized = name.strip().casefold()
                if normalized:
                    names[normalized].append(full_relative)
            for target in parse_wikilinks(page.text):
                normalized = target.strip().replace("\\", "/").removesuffix(".md")
                if not normalized or not any(
                    is_same_or_child(normalized, allowed) for allowed in roots
                ):
                    continue
                try:
                    candidate = safe_target(vault, normalized)
                except VaultError:
                    exists = False
                else:
                    exists = candidate.is_file() or candidate.with_suffix(".md").is_file()
                if not exists:
                    issue(
                        issues,
                        "High",
                        "legacy-broken-qualified-link",
                        full_relative,
                        f"明确路径链接 [[{target}]] 不存在",
                        "核对目标路径；宽松体检不会自动创建或修正页面",
                    )

    for name, paths in names.items():
        unique = sorted(set(paths))
        if len(unique) > 1:
            issue(
                issues,
                "Low",
                "legacy-name-conflict",
                ", ".join(unique),
                f"历史区标题或别名重复：{name}",
                "仅在实际造成链接歧义时改用完整路径，不要求批量改名",
            )
    for item in issues:
        item["scope"] = "legacy"
    return issues, scanned


def main() -> int:
    parser = argparse.ArgumentParser(description="只读检查 Wiki 结构、引用、来源和规则")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--format", choices=("text", "json", "markdown"), default="text")
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument(
        "--scope",
        choices=("managed", "legacy", "system", "all"),
        default="all",
        help="managed=严格内容检查，legacy=历史区宽松检查，system=运行机制检查",
    )
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        config = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config)
        search_paths = parse_search_paths(config)
        wiki_root = safe_target(vault, layout.wiki)
        pages = collect_pages(wiki_root)
        catalog = link_catalog(pages)
        issues: list[dict] = []
        inbound = Counter()
        taxonomy_path = vault / layout.system / TAG_TAXONOMY_FILE
        taxonomy = load_taxonomy(taxonomy_path) if taxonomy_path.is_file() else None
        allowed_tags = known_tags(taxonomy) if taxonomy else set()

        for page in pages:
            full_relative = f"{layout.wiki}/{page.relative}"
            if page.page_type not in {"source-summary", "concept", "topic"}:
                issue(issues, "High", "invalid-page-type", full_relative, f"type={page.page_type or 'missing'}", "页面无法进入稳定工作流", "按对应模板补齐 type")
            if len(re.sub(r"\s+", "", re.sub(r"---.*?---", "", page.text, count=1, flags=re.DOTALL))) < 8:
                issue(issues, "Low", "empty-page", full_relative, "页面几乎没有正文", "补充内容或确认是否保留")
            marker = next((item for item in TEMPLATE_MARKERS if item in page.text), None)
            if marker:
                issue(issues, "Low", "template-remnant", full_relative, f"发现模板占位符 {marker}", "替换模板占位符")

            if taxonomy:
                tags = normalize_tags(page_tags(page), taxonomy)
                minimum = int(taxonomy["min_tags_per_page"])
                maximum = int(taxonomy["max_tags_per_page"])
                if len(tags) < minimum:
                    issue(issues, "Medium", "tags-missing", full_relative, f"标签少于 {minimum} 个", "按标签词表补充类型和主题标签")
                elif len(tags) > maximum:
                    issue(issues, "Low", "tags-excessive", full_relative, f"标签超过 {maximum} 个", "保留最能帮助检索的标签")
                unknown = [tag for tag in tags if tag not in allowed_tags]
                if unknown:
                    issue(issues, "Medium", "tag-unknown", full_relative, f"标签不在词表：{', '.join(unknown)}", "复用词表或先确认新增标签")
                if tags and not any(tag.startswith("类型/") for tag in tags):
                    issue(issues, "Low", "type-tag-missing", full_relative, "缺少 类型/ 标签", "补充与页面 type 对应的标签")
                if tags and not any(tag.startswith("主题/") for tag in tags):
                    issue(issues, "Low", "theme-tag-missing", full_relative, "缺少 主题/ 标签", "补充主要主题标签")
            relation_starts = page.text.count(RELATIONS_START)
            relation_ends = page.text.count(RELATIONS_END)
            if relation_starts != relation_ends or relation_starts > 1:
                issue(issues, "High", "relations-block-invalid", full_relative, "关系受控区块标记不完整或重复", "修正受控标记后再更新关系")
            elif relation_starts == 0:
                issue(issues, "Low", "relations-block-missing", full_relative, "缺少受控相关知识区块", "使用知识关联预览补充区块")

            validation = validate_links(page.text, pages)
            for link in validation["items"]:
                if link["status"] == "valid":
                    inbound[link["matches"][0]] += 1
                elif link["status"] == "missing":
                    issue(issues, "High", "broken-link", full_relative, f"[[{link['target']}]] 不存在", "修正目标或创建经过确认的页面")
                elif link["status"] == "ambiguous":
                    issue(issues, "High", "ambiguous-link", full_relative, f"[[{link['target']}]] 匹配多个页面", "改用完整 Wiki 相对路径")
                else:
                    issue(issues, "High", "empty-link", full_relative, "存在空 Wikilink", "删除空链接或填写真实目标")

            if page.page_type == "source-summary":
                source_path = str(page.metadata.get("source_path", ""))
                source_hash = str(page.metadata.get("source_hash", ""))
                if not source_path or not source_hash:
                    issue(issues, "High", "source-metadata-missing", full_relative, "缺少 source_path 或 source_hash", "重新按来源摘要模板摄入")
                elif source_path:
                    try:
                        source = safe_target(vault, source_path)
                    except VaultError:
                        source = None
                    if source is None or not source.is_file():
                        issue(issues, "High", "raw-source-missing", full_relative, f"原始来源不存在：{source_path}", "确认来源是否移动并更新状态")
                    elif source_hash != sha256_file(source):
                        issue(issues, "Medium", "stale-source-summary", full_relative, "来源哈希已变化", "重新摄入并评估下游影响")
            elif page.page_type == "concept":
                source_links = [target for target in parse_wikilinks(page.text) if target.casefold().startswith("sources/")]
                if not source_links:
                    issue(issues, "Medium", "concept-without-source", full_relative, "概念页没有来源摘要链接", "补充至少一个真实 Sources 引用")
            elif page.page_type == "topic":
                valid_count = validation["counts"]["valid"]
                if "## 引用资料" not in page.text or valid_count == 0:
                    issue(issues, "Medium", "topic-without-citation", full_relative, "专题缺少有效引用", "补充引用资料章节和真实 Wiki 链接")

        names: dict[str, list[str]] = defaultdict(list)
        for page in pages:
            for name in (page.title, *page.aliases):
                if name.strip():
                    names[name.strip().casefold()].append(f"{layout.wiki}/{page.relative}")
        for name, paths in names.items():
            unique = sorted(set(paths))
            if len(unique) > 1:
                issue(issues, "Medium", "alias-conflict", ", ".join(unique), f"标题或别名冲突：{name}", "保留唯一规范名，或使用完整路径链接")

        index_path = wiki_root / "index.md"
        if not index_path.is_file():
            issue(issues, "High", "index-missing", f"{layout.wiki}/index.md", "索引文件不存在", "重新初始化或明确接管索引")
        else:
            index_text = index_path.read_text(encoding="utf-8")
            index_validation = validate_links(index_text, pages)
            for link in index_validation["items"]:
                if link["status"] != "valid":
                    issue(issues, "High", "index-invalid-link", f"{layout.wiki}/index.md", f"索引链接 {link['target'] or '(empty)'} 为 {link['status']}", "预览并重建索引")
                elif link["matches"]:
                    inbound[link["matches"][0]] += 1
            for page in pages:
                if page.page_type in {"concept", "topic"} and page.relative not in inbound:
                    issue(issues, "Low", "orphan-page", f"{layout.wiki}/{page.relative}", "没有被其他 Wiki 页面或索引引用", "连接到相关概念、专题或索引")

        for adapter in ("AGENTS.md", "CLAUDE.md"):
            path = vault / adapter
            if not path.is_file():
                issue(issues, "Critical", "adapter-missing", adapter, "平台入口不存在", "恢复初始化生成的平台入口")
            else:
                text = path.read_text(encoding="utf-8")
                if f"{layout.system}/config.yaml" not in text or f"{layout.system}/Rules/" not in text:
                    issue(issues, "High", "adapter-path-drift", adapter, "入口未指向当前 config 和 Rules", "同步薄适配器路径")
        for rule in RULE_FILES:
            relative = f"{layout.system}/Rules/{rule}"
            if not safe_target(vault, relative).is_file():
                issue(issues, "High", "rule-missing", relative, "运行规则缺失", "从当前 Skill 恢复规则")

        version_path = vault / layout.system / VERSION_FILE
        migrations_path = vault / layout.system / "State" / "migrations.jsonl"
        triage_path = vault / layout.system / "State" / "triage.jsonl"
        if not taxonomy_path.is_file():
            issue(issues, "High", "tag-taxonomy-missing", f"{layout.system}/{TAG_TAXONOMY_FILE}", "标签词表不存在", "从当前 Skill 安装标签词表")
        if not version_path.is_file():
            issue(issues, "High", "version-missing", f"{layout.system}/{VERSION_FILE}", "版本清单不存在", "先运行升级检查，再执行受控迁移")
        else:
            try:
                version = load_version(version_path)
                schema = config_schema(vault / layout.system / "config.yaml")
            except VaultError as exc:
                issue(issues, "High", "version-invalid", f"{layout.system}/{VERSION_FILE}", str(exc), "从可信备份恢复或执行受控迁移")
            else:
                if schema != SCHEMA_VERSION or version.get("schema_version") != schema:
                    issue(issues, "High", "schema-version-drift", f"{layout.system}/config.yaml", f"config={schema}, version={version.get('schema_version')}", "运行升级检查并迁移")
                expected_hashes = version.get("rule_hashes", {})
                actual_hashes = rule_hashes(vault / layout.system / "Rules")
                drift = sorted(
                    name
                    for name in set(expected_hashes) | set(actual_hashes)
                    if expected_hashes.get(name) != actual_hashes.get(name)
                )
                if drift:
                    issue(issues, "Medium", "rule-drift", f"{layout.system}/Rules", f"规则与版本清单不一致：{', '.join(drift)}", "确认是本地定制还是缺失，再决定保留或升级")
        if not migrations_path.is_file():
            issue(issues, "High", "migration-state-missing", f"{layout.system}/State/migrations.jsonl", "迁移状态文件不存在", "通过受控迁移恢复，不要手工伪造历史")
        if not triage_path.is_file():
            issue(issues, "High", "triage-state-missing", f"{layout.system}/State/triage.jsonl", "待处理队列状态文件不存在", "创建空 triage.jsonl；不要伪造队列决定")

        for item in issues:
            item["scope"] = "system" if item["code"] in SYSTEM_ISSUE_CODES else "managed"

        scanned_legacy_roots: list[str] = []
        if args.scope in {"legacy", "all"}:
            legacy, scanned_legacy_roots = legacy_checks(
                vault, search_paths.additional_roots, search_paths.excluded_roots
            )
            issues.extend(legacy)

        if args.scope != "all":
            issues = [item for item in issues if item["scope"] == args.scope]

        issues.sort(key=lambda item: (SEVERITY_ORDER[item["severity"]], item["code"], item["path"].casefold()))
        counts = {severity: sum(item["severity"] == severity for item in issues) for severity in SEVERITY_ORDER}
        scope_counts = {
            scope: sum(item["scope"] == scope for item in issues)
            for scope in ("managed", "legacy", "system")
        }
        report = {
            "status": "clean" if not issues else "issues-found",
            "scope": args.scope,
            "count": len(issues),
            "counts": counts,
            "scope_counts": scope_counts,
            "managed_root": layout.wiki,
            "legacy_roots": scanned_legacy_roots,
            "excluded_roots": list(search_paths.excluded_roots),
            "issues": issues,
        }
        code = 0 if not issues else 1
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "count": 0, "counts": {}, "issues": []}
        code = 2

    output_format = "json" if args.as_json else args.format
    if output_format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    elif output_format == "markdown":
        print(markdown_report(report), end="")
    else:
        print(f"状态：{report['status']}")
        for severity, count in report.get("counts", {}).items():
            print(f"{severity}: {count}")
        for item in report.get("issues", []):
            print(f"- [{item['severity']}] {item['code']} {item['path']}: {item['evidence']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
