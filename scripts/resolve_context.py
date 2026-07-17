#!/usr/bin/env python3
"""Resolve the minimum personal context required for a task."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vault_common import (
    SYSTEM_PATH,
    VaultError,
    is_same_or_child,
    parse_config_paths,
    parse_context_paths,
    safe_target,
)


ROUTES = {
    "query": (),
    "writing": ("Profile.md", "Writing-Style.md", "Audience.md"),
    "personal": ("Profile.md", "Preferences.md"),
    "lint": (),
}


def context_config(path: Path) -> tuple[str, str | None, str]:
    mode = "local"
    runtime_brief: str | None = None
    route_mode = "builtin"
    active = False
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        indent = len(raw_line) - len(raw_line.lstrip())
        if indent == 0:
            active = stripped == "context:"
            continue
        if not active or indent != 2 or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        value = value.strip().strip('"').strip("'")
        if key == "mode" and value:
            mode = value
        elif key == "runtime_brief" and value not in {"", "null", "~"}:
            runtime_brief = value
        elif key == "route_mode" and value:
            route_mode = value
    return mode, runtime_brief, route_mode


def main() -> int:
    parser = argparse.ArgumentParser(description="按任务选择最小个人上下文")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--task", choices=tuple(ROUTES), default="query")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        vault = args.vault.expanduser().resolve()
        config = vault / SYSTEM_PATH / "config.yaml"
        layout = parse_config_paths(config)
        mode, runtime_brief, route_mode = context_config(config)
        context_paths = parse_context_paths(config)
        selected: list[str] = []
        missing: list[str] = []
        if route_mode == "builtin":
            task_files = ROUTES[args.task]
        elif route_mode == "configured":
            task_files = getattr(context_paths, f"{args.task}_files")
        else:
            raise VaultError(f"不支持的 context.route_mode：{route_mode}")
        if task_files:
            if mode == "runtime_brief":
                if not runtime_brief:
                    raise VaultError("context.mode 为 runtime_brief，但未配置 runtime_brief")
                brief = Path(runtime_brief).expanduser()
                if not brief.is_absolute():
                    brief = safe_target(vault, runtime_brief)
                    display = runtime_brief.replace("\\", "/")
                else:
                    display = str(brief)
                if not brief.is_file():
                    missing.append(display)
                else:
                    selected.append(display)
            elif mode == "local":
                for name in task_files:
                    relative = f"{layout.context}/{name}"
                    if any(
                        is_same_or_child(relative, blocked)
                        for blocked in context_paths.excluded_roots
                    ):
                        raise VaultError(f"Context 文件位于排除区：{relative}")
                    if safe_target(vault, relative).is_file():
                        selected.append(relative)
                    else:
                        missing.append(relative)
            else:
                raise VaultError(f"不支持的 context.mode：{mode}")
        report = {
            "status": "ok" if not missing else "incomplete",
            "task": args.task,
            "mode": mode,
            "route_mode": route_mode,
            "selected": selected,
            "missing": missing,
            "excluded_roots": list(context_paths.excluded_roots),
        }
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "selected": [], "missing": []}
        code = 2
    else:
        code = 0 if not missing else 1
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        for item in report.get("selected", []):
            print(f"- {item}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
