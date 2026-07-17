#!/usr/bin/env python3
"""Preview or record source queue decisions without modifying source files."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from source_state import collect_sources, load_state, utc_now
from triage_state import atomic_write_triage, load_triage
from vault_common import (
    SYSTEM_PATH,
    VaultError,
    normalize_relative,
    parse_config_paths,
    parse_scan_excluded_files,
    parse_scan_extensions,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="预览或记录资料待处理队列决定")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--source", action="append", required=True)
    parser.add_argument(
        "--set", dest="target_status", required=True,
        choices=("selected", "deferred", "excluded", "pending"),
    )
    parser.add_argument("--note", default="")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        config = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config)
        current, warnings = collect_sources(
            vault,
            layout,
            parse_scan_extensions(config) or None,
            parse_scan_excluded_files(config),
        )
        processed = load_state(vault / layout.system / "State" / "sources.jsonl")
        triage_path = vault / layout.system / "State" / "triage.jsonl"
        triage = load_triage(triage_path)
        sources = list(
            dict.fromkeys(normalize_relative(item, "source") for item in args.source)
        )
        changes: list[dict] = []
        for source in sources:
            if source not in current:
                raise VaultError(f"来源不在当前扫描候选中：{source}")
            if source in processed:
                raise VaultError(f"来源已经提交处理状态，不能进入待处理队列：{source}")
            previous = triage.get(source, {}).get("status", "pending")
            changes.append({"path": source, "from": previous, "to": args.target_status})

        report = {
            "status": "updated" if args.write else "preview",
            "target_status": args.target_status,
            "changes": changes,
            "warnings": warnings,
        }
        if args.write:
            decided_at = utc_now()
            for source in sources:
                if args.target_status == "pending":
                    triage.pop(source, None)
                    continue
                metadata = current[source]
                triage[source] = {
                    "schema_version": 1,
                    "path": source,
                    "hash": metadata["hash"],
                    "size": metadata["size"],
                    "mtime_ns": metadata["mtime_ns"],
                    "status": args.target_status,
                    "decided_at": decided_at,
                    "note": args.note or None,
                }
            atomic_write_triage(triage_path, triage)
            operations = vault / layout.system / "State" / "operations.md"
            with operations.open("a", encoding="utf-8") as handle:
                handle.write(
                    f"\n## [{decided_at}] triage | {args.target_status}\n"
                    f"资料数：{len(sources)}\n"
                )
                for source in sources:
                    handle.write(f"- {source}\n")
                if args.note:
                    handle.write(f"说明：{args.note}\n")
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "changes": []}
        code = 2
    else:
        code = 0
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for item in report.get("changes", []):
            print(f"- {item['path']}: {item['from']} -> {item['to']}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
