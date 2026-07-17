#!/usr/bin/env python3
"""Unified user-triggered prepare/finalize entry for Wiki updates."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from vault_common import VaultError


SCRIPT_ROOT = Path(__file__).resolve().parent


def run_json(name: str, vault: Path, *arguments: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(SCRIPT_ROOT / name), str(vault), *arguments, "--json"],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode not in (0, 1):
        message = result.stdout.strip() or result.stderr.strip()
        raise VaultError(f"{name} 运行失败：{message}")
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise VaultError(f"{name} 未返回有效 JSON") from exc


def prepare(vault: Path) -> dict:
    scan = run_json("scan_changes.py", vault)
    status = run_json("wiki_status.py", vault)
    index = run_json("rebuild_index.py", vault)
    enrichment = run_json("build_relation_context.py", vault, "--summary")
    coverage = run_json("audit_knowledge_coverage.py", vault)
    topics = run_json("build_topic_candidates.py", vault)
    freshness = run_json("audit_freshness.py", vault)
    managed = run_json("lint_wiki.py", vault, "--scope", "managed")
    system = run_json("lint_wiki.py", vault, "--scope", "system")
    queue = status["queue"]
    semantic_action_required = (
        any(queue[key] for key in ("pending", "selected", "needs_attention"))
        or enrichment["pages_without_tags"] > 0
    )
    return {
        "status": "ready",
        "stage": "prepare",
        "writes": False,
        "semantic_action_required": semantic_action_required,
        "queue": queue,
        "changes": scan["counts"],
        "index_preview": index,
        "enrichment": enrichment,
        "knowledge_coverage": {
            "wiki": coverage["wiki"],
            "search_coverage": coverage["search_coverage"],
            "gaps": coverage["gaps"],
        },
        "topic_candidates": {
            "count": topics["count"],
            "top": [item["title"] for item in topics["candidates"][:5]],
        },
        "freshness": {
            "count": freshness["count"],
            "counts": freshness["counts"],
            "top": [item["path"] for item in freshness["items"][:5]],
        },
        "health": {
            "managed": managed["status"],
            "system": system["status"],
        },
        "next_step": (
            "先判断并处理 pending、selected 或 needs_attention 资料，再运行 finalize"
            if semantic_action_required
            else "没有需要语义处理的资料；可以运行 finalize 校验并刷新索引"
        ),
    }


def finalize(vault: Path, write: bool) -> dict:
    index_arguments = ("--write",) if write else ()
    index = run_json("rebuild_index.py", vault, *index_arguments)
    managed = run_json("lint_wiki.py", vault, "--scope", "managed")
    system = run_json("lint_wiki.py", vault, "--scope", "system")
    status = run_json("wiki_status.py", vault)
    return {
        "status": "completed" if write else "preview",
        "stage": "finalize",
        "writes": write,
        "index": index,
        "queue": status["queue"],
        "wiki": status["wiki"],
        "health": {
            "managed": managed["status"],
            "system": system["status"],
        },
    }


def emit(report: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(f"阶段：{report['stage']}")
    print(f"状态：{report['status']}")
    print(f"发生写入：{'是' if report['writes'] else '否'}")
    print(f"队列：{report['queue']}")
    print(f"健康状态：{report['health']}")
    if report.get("next_step"):
        print(f"下一步：{report['next_step']}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="知识库统一更新入口；prepare 只读，finalize 可显式写入索引"
    )
    parser.add_argument("vault", type=Path)
    parser.add_argument("--stage", choices=("prepare", "finalize"), default="prepare")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        if args.write and args.stage != "finalize":
            raise VaultError("--write 只能与 --stage finalize 一起使用")
        report = prepare(vault) if args.stage == "prepare" else finalize(vault, args.write)
        emit(report, args.as_json)
        return 0
    except (VaultError, OSError) as exc:
        report = {"status": "error", "error": str(exc)}
        if args.as_json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"错误：{exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
