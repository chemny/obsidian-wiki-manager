#!/usr/bin/env python3
"""Commit a verified ingest result to source state and operation log."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

from source_state import (
    atomic_write_state,
    is_source_path,
    load_state,
    sha256_file,
    utc_now,
)
from vault_common import (
    SYSTEM_PATH,
    VaultError,
    is_same_or_child,
    normalize_relative,
    parse_config_paths,
    safe_target,
)


def emit(report: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        print(f"来源：{report.get('source', '')}")


def require_file(vault: Path, relative: str, label: str) -> Path:
    target = safe_target(vault, relative)
    if not target.is_file():
        raise VaultError(f"{label}不存在：{relative}")
    return target


def frontmatter(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---\s*(?:\n|$)", text, re.DOTALL)
    if not match:
        raise VaultError(f"页面缺少 frontmatter：{path}")
    values: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        key, value = line.split(":", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def main() -> int:
    parser = argparse.ArgumentParser(
        description="在 Wiki 页面验证通过后提交资料处理状态"
    )
    parser.add_argument("vault", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--status", choices=("processed", "failed"), default="processed")
    parser.add_argument("--summary")
    parser.add_argument("--wiki-page", action="append", default=[])
    parser.add_argument("--error")
    parser.add_argument("--expected-hash")
    parser.add_argument("--moved-from")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        source_relative = normalize_relative(args.source, "source")
        if not is_source_path(source_relative, layout):
            raise VaultError(f"来源不在 Inbox 或 Sources 中：{source_relative}")
        source = require_file(vault, source_relative, "来源文件")
        source_hash = sha256_file(source)
        if args.expected_hash and args.expected_hash != source_hash:
            raise VaultError("来源内容已变化，expected-hash 与当前哈希不一致")

        summary_relative: str | None = None
        pages: list[str] = []
        if args.status == "processed":
            if not args.summary:
                raise VaultError("processed 状态必须提供 --summary")
            summary_relative = normalize_relative(args.summary, "summary")
            expected_summary_root = f"{layout.wiki}/Sources"
            if not is_same_or_child(summary_relative, expected_summary_root):
                raise VaultError(
                    f"来源摘要必须位于 {expected_summary_root}：{summary_relative}"
                )
            summary_file = require_file(vault, summary_relative, "来源摘要")
            summary_meta = frontmatter(summary_file)
            if summary_meta.get("type") != "source-summary":
                raise VaultError("来源摘要的 type 必须是 source-summary")
            if summary_meta.get("source_path") != source_relative:
                raise VaultError("来源摘要的 source_path 与当前来源不一致")
            if summary_meta.get("source_hash") != source_hash:
                raise VaultError("来源摘要的 source_hash 与当前来源不一致")
            pages.append(summary_relative)
            for raw_page in args.wiki_page:
                page = normalize_relative(raw_page, "wiki-page")
                if not is_same_or_child(page, layout.wiki):
                    raise VaultError(f"Wiki 页面不在 {layout.wiki}：{page}")
                wiki_file = require_file(vault, page, "Wiki 页面")
                page_type = frontmatter(wiki_file).get("type")
                if page_type not in {"source-summary", "concept", "topic"}:
                    raise VaultError(f"不支持的 Wiki 页面类型：{page_type or 'missing'}")
                pages.append(page)
        elif not args.error:
            raise VaultError("failed 状态必须提供 --error")

        state_path = vault / layout.system / "State" / "sources.jsonl"
        state = load_state(state_path)
        moved_from = (
            normalize_relative(args.moved_from, "moved-from")
            if args.moved_from
            else None
        )
        if moved_from:
            previous = state.get(moved_from)
            if not previous:
                raise VaultError(f"moved-from 不在状态中：{moved_from}")
            if previous.get("hash") != source_hash:
                raise VaultError("moved-from 的已处理哈希与当前来源不一致")

        stat = source.stat()
        timestamp = utc_now()
        entry = {
            "schema_version": 1,
            "path": source_relative,
            "hash": source_hash,
            "size": stat.st_size,
            "mtime_ns": stat.st_mtime_ns,
            "status": args.status,
            "processed_at": timestamp,
            "source_summary": summary_relative,
            "wiki_pages": sorted(set(pages), key=str.casefold),
            "error": args.error if args.status == "failed" else None,
        }
        report = {
            "status": "dry-run" if args.dry_run else args.status,
            "source": source_relative,
            "hash": source_hash,
            "moved_from": moved_from,
            "source_summary": summary_relative,
            "wiki_pages": entry["wiki_pages"],
        }
        if args.dry_run:
            emit(report, args.as_json)
            return 0

        if moved_from:
            state.pop(moved_from, None)
        state[source_relative] = entry
        atomic_write_state(state_path, state)

        operations = vault / layout.system / "State" / "operations.md"
        page_text = ", ".join(entry["wiki_pages"]) or "无"
        with operations.open("a", encoding="utf-8") as handle:
            handle.write(
                f"\n## [{timestamp}] ingest | {source_relative}\n"
                f"状态：{args.status}\n"
                f"哈希：{source_hash}\n"
                f"页面：{page_text}\n"
            )
            if args.error:
                handle.write(f"错误：{args.error}\n")
        emit(report, args.as_json)
        return 0
    except (VaultError, OSError) as exc:
        emit(
            {
                "status": "error",
                "source": args.source,
                "error": str(exc),
            },
            args.as_json,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
