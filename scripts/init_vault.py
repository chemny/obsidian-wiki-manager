#!/usr/bin/env python3
"""Safely initialize or connect an Obsidian Vault."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from vault_common import (
    ASSET_ROOT,
    CONTEXT_FILES,
    REFERENCE_ROOT,
    RULE_FILES,
    SYSTEM_PATH,
    TEMPLATE_FILES,
    TAG_TAXONOMY_FILE,
    VaultError,
    choose_layout,
    inspect_vault,
    parse_config_paths,
    render_config,
    safe_target,
    validate_vault,
)
from versioning import version_payload


OPERATIONS_LOG = """# Obsidian Wiki Manager 操作记录

此文件由系统追加记录初始化、摄入、查询归档、更新、体检和规则迁移。
"""


def file_payloads(layout) -> dict[str, bytes]:
    payloads: dict[str, bytes] = {
        "首页.md": (ASSET_ROOT / "首页.md").read_bytes(),
        "AGENTS.md": (ASSET_ROOT / "AGENTS.md").read_bytes(),
        "CLAUDE.md": (ASSET_ROOT / "CLAUDE.md").read_bytes(),
        f"{layout.wiki}/index.md": (
            ASSET_ROOT / "20-Wiki" / "index.md"
        ).read_bytes(),
        f"{layout.system}/README.md": (
            ASSET_ROOT / "90-Wiki-Manager" / "README.md"
        ).read_bytes(),
        f"{layout.system}/config.yaml": render_config(layout).encode("utf-8"),
        f"{layout.system}/{TAG_TAXONOMY_FILE}": (
            ASSET_ROOT / "90-Wiki-Manager" / TAG_TAXONOMY_FILE
        ).read_bytes(),
        f"{layout.system}/State/sources.jsonl": b"",
        f"{layout.system}/State/triage.jsonl": b"",
        f"{layout.system}/State/migrations.jsonl": b"",
        f"{layout.system}/State/operations.md": OPERATIONS_LOG.encode("utf-8"),
    }
    for name in CONTEXT_FILES:
        payloads[f"{layout.context}/{name}"] = (
            ASSET_ROOT / "30-Context" / name
        ).read_bytes()
    for name in TEMPLATE_FILES:
        payloads[f"{layout.system}/Templates/{name}"] = (
            ASSET_ROOT / "90-Wiki-Manager" / "Templates" / name
        ).read_bytes()
    for name in RULE_FILES:
        payloads[f"{layout.system}/Rules/{name}"] = (
            REFERENCE_ROOT / name
        ).read_bytes()
    hashes = {
        name: hashlib.sha256(
            payloads[f"{layout.system}/Rules/{name}"]
        ).hexdigest()
        for name in RULE_FILES
    }
    payloads[f"{layout.system}/version.json"] = version_payload(hashes)
    return payloads


def directory_paths(layout) -> list[str]:
    requested = [
        layout.inbox,
        layout.clippings,
        *layout.sources,
        layout.wiki,
        f"{layout.wiki}/Sources",
        f"{layout.wiki}/Concepts",
        f"{layout.wiki}/Topics",
        layout.context,
        layout.system,
        f"{layout.system}/Rules",
        f"{layout.system}/State",
        f"{layout.system}/Templates",
    ]
    expanded: dict[str, None] = {}
    for relative in requested:
        parts = Path(relative).parts
        for length in range(1, len(parts) + 1):
            expanded[Path(*parts[:length]).as_posix()] = None
    return list(expanded)


def build_plan(vault: Path, layout) -> tuple[list[str], list[str], dict[str, bytes]]:
    actions: list[str] = []
    conflicts: list[str] = []
    payloads = file_payloads(layout)

    for relative in directory_paths(layout):
        target = safe_target(vault, relative)
        if target.exists() and not target.is_dir():
            conflicts.append(f"需要目录但已存在文件：{relative}")
        elif not target.exists():
            actions.append(f"create_dir: {relative}")

    for relative, payload in payloads.items():
        target = safe_target(vault, relative)
        if target.exists():
            if not target.is_file():
                conflicts.append(f"需要文件但已存在目录：{relative}")
            elif target.read_bytes() != payload:
                conflicts.append(f"文件已存在且内容不同：{relative}")
        else:
            actions.append(f"create_file: {relative}")
    return actions, conflicts, payloads


def apply_plan(vault: Path, layout, payloads: dict[str, bytes]) -> None:
    created_files: list[Path] = []
    created_directories: list[Path] = []
    try:
        for relative in sorted(
            directory_paths(layout), key=lambda value: (value.count("/"), value)
        ):
            target = safe_target(vault, relative)
            if not target.exists():
                target.mkdir()
                created_directories.append(target)
        for relative, payload in payloads.items():
            target = safe_target(vault, relative)
            if target.exists():
                continue
            with target.open("xb") as handle:
                handle.write(payload)
            created_files.append(target)
    except Exception:
        for target in reversed(created_files):
            if target.exists():
                target.unlink()
        for target in reversed(created_directories):
            if target.exists():
                try:
                    target.rmdir()
                except OSError:
                    pass
        raise


def emit(report: dict, as_json: bool) -> None:
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return
    print(f"状态：{report['status']}")
    print(f"模式：{report.get('mode', 'unknown')}")
    if report.get("actions"):
        print("计划或完成的操作：")
        for action in report["actions"]:
            print(f"- {action}")
    if report.get("conflicts"):
        print("冲突：")
        for conflict in report["conflicts"]:
            print(f"- {conflict}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="安全初始化空白 Vault 或接入已有 Vault"
    )
    parser.add_argument("vault", type=Path)
    parser.add_argument("--mode", choices=("auto", "new", "existing"), default="auto")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    parser.add_argument("--inbox")
    parser.add_argument("--clippings")
    parser.add_argument("--source", action="append", dest="sources")
    parser.add_argument("--wiki")
    parser.add_argument("--context")
    args = parser.parse_args()

    try:
        vault = args.vault.expanduser()
        inspection = inspect_vault(vault)
        content_items = [
            name
            for name in inspection["top_level"]
            if name not in {".obsidian", ".DS_Store"}
        ]
        if args.mode == "new" and content_items:
            raise VaultError("new 模式要求空目录；当前 Vault 已包含文件")
        effective_mode = (
            inspection["mode"] if args.mode == "auto" else args.mode
        )
        overrides = (
            args.inbox,
            args.clippings,
            args.sources,
            args.wiki,
            args.context,
        )
        if inspection["mode"] == "managed":
            if any(value for value in overrides):
                raise VaultError(
                    "已初始化 Vault 不能通过 init 修改路径；请使用后续迁移流程"
                )
            layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        else:
            inspection_for_layout = dict(inspection)
            inspection_for_layout["mode"] = effective_mode
            layout = choose_layout(
                inspection_for_layout,
                inbox=args.inbox,
                clippings=args.clippings,
                sources=args.sources,
                wiki=args.wiki,
                context=args.context,
            )
        actions, conflicts, payloads = build_plan(vault, layout)
        if args.dry_run:
            emit(
                {
                    "status": "dry-run",
                    "mode": effective_mode,
                    "layout": asdict(layout),
                    "actions": actions,
                    "conflicts": conflicts,
                },
                args.as_json,
            )
            return 0
        if conflicts:
            emit(
                {
                    "status": "conflict",
                    "mode": effective_mode,
                    "layout": asdict(layout),
                    "actions": [],
                    "conflicts": conflicts,
                },
                args.as_json,
            )
            return 2

        apply_plan(vault, layout, payloads)
        validation = validate_vault(vault)
        status = "initialized" if actions else "unchanged"
        report = {
            "status": status,
            "mode": effective_mode,
            "layout": asdict(layout),
            "actions": actions,
            "conflicts": [],
            "validation": validation,
        }
        emit(report, args.as_json)
        return 0 if validation["valid"] else 1
    except (VaultError, OSError) as exc:
        emit(
            {
                "status": "error",
                "actions": [],
                "conflicts": [str(exc)],
            },
            args.as_json,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
