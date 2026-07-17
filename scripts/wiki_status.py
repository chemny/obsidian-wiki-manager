#!/usr/bin/env python3
"""Read-only beginner-facing status dashboard for a managed Vault."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from source_state import collect_sources, load_state, scan_state
from triage_state import load_triage, queue_status
from vault_common import (
    SYSTEM_PATH,
    VaultError,
    parse_config_paths,
    parse_scan_excluded_files,
    parse_scan_extensions,
    safe_target,
)
from wiki_common import collect_pages


def lint_status(vault: Path, scope: str) -> dict:
    script = Path(__file__).with_name("lint_wiki.py")
    result = subprocess.run(
        [sys.executable, str(script), str(vault), "--scope", scope, "--json"],
        text=True, capture_output=True, check=False,
    )
    if result.returncode not in (0, 1):
        raise VaultError(result.stdout.strip() or result.stderr.strip())
    return json.loads(result.stdout)


def main() -> int:
    parser = argparse.ArgumentParser(description="查看知识库、资料队列和系统健康状态")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        if args.limit < 0 or args.limit > 100:
            raise VaultError("limit 必须在 0 到 100 之间")
        vault = args.vault.expanduser().resolve()
        config = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config)
        excluded_files = parse_scan_excluded_files(config)
        current, warnings = collect_sources(
            vault, layout, parse_scan_extensions(config) or None, excluded_files
        )
        state = load_state(vault / layout.system / "State" / "sources.jsonl")
        scan = scan_state(current, state)
        triage = load_triage(vault / layout.system / "State" / "triage.jsonl")
        queue = Counter()
        stale_decisions: list[str] = []
        candidates: dict[str, list[str]] = {
            "pending": [], "selected": [], "deferred": [], "excluded": [],
            "processed": [], "needs_attention": [],
        }
        for item in scan["items"]:
            status, stale = queue_status(item, triage)
            queue[status] += 1
            candidates[status].append(item["path"])
            if stale:
                stale_decisions.append(item["path"])
        queue["permanent_excluded"] = len(excluded_files)

        pages = collect_pages(safe_target(vault, layout.wiki))
        page_counts = Counter(page.page_type or "unknown" for page in pages)
        managed = lint_status(vault, "managed")
        system = lint_status(vault, "system")
        report = {
            "status": "clean" if managed["status"] == system["status"] == "clean" else "attention",
            "queue": {
                key: queue[key]
                for key in (
                    "processed", "pending", "selected", "deferred", "excluded",
                    "needs_attention", "permanent_excluded",
                )
            },
            "wiki": {
                "source_summaries": page_counts["source-summary"],
                "concepts": page_counts["concept"],
                "topics": page_counts["topic"],
                "unknown": page_counts["unknown"],
            },
            "health": {
                "managed": managed["status"],
                "system": system["status"],
            },
            "stale_decisions": sorted(stale_decisions, key=str.casefold),
            "candidates": {
                key: sorted(values, key=str.casefold)[: args.limit]
                for key, values in candidates.items()
            },
            "warnings": warnings,
        }
        code = 0 if report["status"] == "clean" else 1
    except (VaultError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        report = {"status": "error", "error": str(exc)}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("知识库状态")
        print(f"已处理：{report['queue']['processed']}")
        print(f"待判断：{report['queue']['pending']}")
        print(f"已选中：{report['queue']['selected']}")
        print(f"暂缓处理：{report['queue']['deferred']}")
        print(f"永久排除：{report['queue']['permanent_excluded'] + report['queue']['excluded']}")
        print(f"需要关注：{report['queue']['needs_attention']}")
        print("\nAI-Wiki")
        print(f"来源摘要：{report['wiki']['source_summaries']}")
        print(f"概念：{report['wiki']['concepts']}")
        print(f"专题：{report['wiki']['topics']}")
        print(f"\n系统体检：{report['status']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
