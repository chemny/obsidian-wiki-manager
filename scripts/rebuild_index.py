#!/usr/bin/env python3
"""Rebuild the controlled section of 20-Wiki/index.md."""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from vault_common import SYSTEM_PATH, VaultError, parse_config_paths, safe_target


START = "<!-- OWM:INDEX:START -->"
END = "<!-- OWM:INDEX:END -->"
CATEGORIES = (
    ("Sources", "来源摘要"),
    ("Concepts", "概念"),
    ("Topics", "专题"),
)


def page_metadata(path: Path, wiki_root: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    title_match = re.search(r"^#\s+(.+?)\s*$", text, re.MULTILINE)
    title = title_match.group(1).strip() if title_match else path.stem
    summary_match = re.search(r"^>\s+(.+?)\s*$", text, re.MULTILINE)
    summary = summary_match.group(1).strip() if summary_match else ""
    if any(character in title for character in ("|", "]")):
        raise VaultError(f"页面标题包含不安全的 Wikilink 字符：{path}")
    target = path.relative_to(wiki_root).with_suffix("").as_posix()
    return {"title": title, "summary": summary, "target": target}


def generated_block(wiki_root: Path) -> tuple[str, dict[str, int]]:
    lines = [START]
    counts: dict[str, int] = {}
    for directory_name, heading in CATEGORIES:
        lines.extend(["", f"## {heading}", ""])
        directory = wiki_root / directory_name
        pages = []
        if directory.is_dir():
            for path in directory.rglob("*.md"):
                if any(part.startswith(".") for part in path.relative_to(directory).parts):
                    continue
                pages.append(page_metadata(path, wiki_root))
        pages.sort(key=lambda item: (item["title"].casefold(), item["target"].casefold()))
        counts[directory_name] = len(pages)
        if pages:
            for page in pages:
                suffix = f" — {page['summary']}" if page["summary"] else ""
                lines.append(
                    f"- [[{page['target']}|{page['title']}]]{suffix}"
                )
        else:
            lines.append("- 暂无")
    lines.extend(["", END])
    return "\n".join(lines), counts


def replace_updated_date(text: str) -> str:
    today = datetime.now(timezone.utc).date().isoformat()
    if re.search(r"^updated:\s*.*$", text, re.MULTILINE):
        return re.sub(
            r"^updated:\s*.*$",
            f"updated: {today}",
            text,
            count=1,
            flags=re.MULTILINE,
        )
    return text


def build_content(current: str, block: str, adopt: bool) -> str:
    if START in current and END in current:
        before, remainder = current.split(START, 1)
        _, after = remainder.split(END, 1)
        proposed = (before.rstrip() + "\n\n" + block + after).rstrip() + "\n"
        if proposed == current:
            return current
        return replace_updated_date(proposed)
    if not adopt:
        raise VaultError("index.md 不含受控标记；使用 --adopt 明确接管")
    today = datetime.now(timezone.utc).date().isoformat()
    return (
        "---\n"
        "type: wiki-index\n"
        f"updated: {today}\n"
        "---\n\n"
        "# Wiki 索引\n\n"
        f"{block}\n"
    )


def atomic_write(path: Path, content: str) -> None:
    temporary_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary_name = handle.name
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and Path(temporary_name).exists():
            Path(temporary_name).unlink()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="预览或重建 Wiki 索引的受控生成区"
    )
    parser.add_argument("vault", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--adopt", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()

    try:
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        wiki_root = safe_target(vault, layout.wiki)
        index_path = wiki_root / "index.md"
        if not index_path.is_file():
            raise VaultError(f"缺少 Wiki 索引：{layout.wiki}/index.md")
        current = index_path.read_text(encoding="utf-8")
        block, counts = generated_block(wiki_root)
        proposed = build_content(current, block, args.adopt)
        changed = proposed != current
        status = "preview"
        if args.write:
            if changed:
                atomic_write(index_path, proposed)
                status = "updated"
            else:
                status = "unchanged"
        report = {
            "status": status,
            "index": index_path.relative_to(vault).as_posix(),
            "changed": changed,
            "counts": counts,
        }
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc)}
        if args.as_json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            print(f"错误：{exc}")
        return 2

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        print(f"索引：{report['index']}")
        for category, count in report["counts"].items():
            print(f"{category}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
