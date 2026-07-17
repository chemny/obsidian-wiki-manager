#!/usr/bin/env python3
"""Read-only incremental scan for Inbox and Sources."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from source_state import collect_sources, load_state, scan_state
from triage_state import load_triage, queue_status
from vault_common import (
    SYSTEM_PATH,
    VaultError,
    parse_config_paths,
    parse_scan_excluded_files,
    parse_scan_extensions,
)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="只读扫描 Inbox 与 Sources 的新增、修改、移动和缺失"
    )
    parser.add_argument("vault", type=Path)
    parser.add_argument("--extension", action="append", dest="extensions")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    try:
        vault = args.vault.expanduser().resolve()
        config_path = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config_path)
        configured_extensions = parse_scan_extensions(config_path)
        excluded_files = parse_scan_excluded_files(config_path)
        selected_extensions = args.extensions or configured_extensions or None
        current, warnings = collect_sources(
            vault, layout, selected_extensions, excluded_files
        )
        state = load_state(vault / layout.system / "State" / "sources.jsonl")
        scanned = scan_state(current, state)
        triage = load_triage(vault / layout.system / "State" / "triage.jsonl")
        queue_counts = {
            "processed": 0,
            "pending": 0,
            "selected": 0,
            "deferred": 0,
            "excluded": 0,
            "needs_attention": 0,
        }
        stale_decisions: list[str] = []
        for item in scanned["items"]:
            status, stale = queue_status(item, triage)
            item["queue_status"] = status
            queue_counts[status] += 1
            if stale:
                item["triage_stale"] = True
                stale_decisions.append(item["path"])
        report = {
            "vault": str(vault),
            **scanned,
            "queue_counts": queue_counts,
            "stale_decisions": sorted(stale_decisions, key=str.casefold),
            "warnings": warnings,
            "excluded_files": list(excluded_files),
        }
    except (VaultError, OSError) as exc:
        report = {"error": str(exc)}
        if args.as_json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"错误：{exc}")
        return 2

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for status, count in report["counts"].items():
            print(f"{status}: {count}")
        for status, count in report.get("queue_counts", {}).items():
            print(f"queue.{status}: {count}")
        for item in report["items"]:
            if item["status"] != "unchanged":
                suffix = (
                    f" <- {item['moved_from']}"
                    if item["status"] == "moved"
                    else ""
                )
                print(f"- {item['status']}: {item['path']}{suffix}")
        for warning in report["warnings"]:
            print(f"- warning: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
