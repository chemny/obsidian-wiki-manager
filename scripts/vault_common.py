#!/usr/bin/env python3
"""Shared, dependency-free helpers for Obsidian Wiki Manager."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


SKILL_ROOT = Path(__file__).resolve().parents[1]
ASSET_ROOT = SKILL_ROOT / "assets" / "vault"
REFERENCE_ROOT = SKILL_ROOT / "references"
SYSTEM_PATH = "90-Wiki-Manager"

RULE_FILES = (
    "architecture.md",
    "permissions.md",
    "state-schema.md",
    "ingest.md",
    "enrichment.md",
    "coverage.md",
    "query.md",
    "update.md",
    "product-feedback.md",
    "freshness.md",
    "lint.md",
    "migration.md",
)
CONTEXT_FILES = (
    "Profile.md",
    "Writing-Style.md",
    "Audience.md",
    "Preferences.md",
)
TEMPLATE_FILES = (
    "source-summary.md",
    "concept.md",
    "topic.md",
)
TAG_TAXONOMY_FILE = "tag-taxonomy.json"


class VaultError(ValueError):
    """Raised when a Vault path or configuration is unsafe."""


@dataclass(frozen=True)
class Layout:
    inbox: str
    clippings: str
    sources: tuple[str, ...]
    wiki: str
    context: str
    system: str = SYSTEM_PATH


@dataclass(frozen=True)
class SearchPaths:
    additional_roots: tuple[str, ...] = ()
    product_roots: tuple[str, ...] = ()
    feishu_roots: tuple[str, ...] = ()
    excluded_roots: tuple[str, ...] = ()


@dataclass(frozen=True)
class ContextPaths:
    query_files: tuple[str, ...] = ()
    writing_files: tuple[str, ...] = ()
    personal_files: tuple[str, ...] = ()
    lint_files: tuple[str, ...] = ()
    excluded_roots: tuple[str, ...] = ()


def normalize_relative(value: str, field: str) -> str:
    normalized = value.strip().replace("\\", "/").strip("/")
    if not normalized:
        raise VaultError(f"{field} 不能为空")
    if value.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", value):
        raise VaultError(f"{field} 必须是 Vault 内的相对路径")
    parts = Path(normalized).parts
    if any(part in {"", ".", ".."} for part in parts):
        raise VaultError(f"{field} 不能包含 . 或 ..")
    if any(part.lower() == ".obsidian" for part in parts):
        raise VaultError(f"{field} 不能指向 .obsidian")
    return Path(*parts).as_posix()


def safe_target(vault: Path, relative: str) -> Path:
    root = vault.resolve()
    target = (root / relative).resolve(strict=False)
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise VaultError(f"路径越出 Vault：{relative}") from exc
    return target


def _normalized_name(name: str) -> str:
    return re.sub(r"[\s_\-]+", "", name).lower()


def is_same_or_child(candidate: str, parent: str) -> bool:
    candidate_parts = Path(candidate).parts
    parent_parts = Path(parent).parts
    return (
        len(candidate_parts) >= len(parent_parts)
        and candidate_parts[: len(parent_parts)] == parent_parts
    )


def validate_layout_boundaries(layout: Layout) -> None:
    read_only = [layout.inbox, layout.clippings, *layout.sources]
    managed = [layout.wiki, layout.context, layout.system]
    for read_path in read_only:
        for managed_path in managed:
            if is_same_or_child(read_path, managed_path) or is_same_or_child(
                managed_path, read_path
            ):
                raise VaultError(
                    f"只读路径与可写路径不能重叠：{read_path} / {managed_path}"
                )
    for index, first in enumerate(managed):
        for second in managed[index + 1 :]:
            if is_same_or_child(first, second) or is_same_or_child(second, first):
                raise VaultError(f"可写区域不能互相嵌套：{first} / {second}")


def _candidate_directories(vault: Path) -> list[Path]:
    candidates: list[Path] = []
    for child in sorted(vault.iterdir(), key=lambda item: item.name.lower()):
        if not child.is_dir() or child.name == ".obsidian":
            continue
        candidates.append(child)
        for grandchild in sorted(child.iterdir(), key=lambda item: item.name.lower()):
            if grandchild.is_dir() and not grandchild.name.startswith("."):
                candidates.append(grandchild)
    return candidates


def inspect_vault(vault: Path) -> dict:
    vault = vault.expanduser()
    if not vault.exists():
        raise VaultError(f"Vault 不存在：{vault}")
    if not vault.is_dir():
        raise VaultError(f"Vault 路径不是目录：{vault}")

    top_level = sorted(item.name for item in vault.iterdir())
    content_items = [
        name for name in top_level if name not in {".obsidian", ".DS_Store"}
    ]
    managed = (vault / SYSTEM_PATH / "config.yaml").is_file()
    mode = "managed" if managed else ("new" if not content_items else "existing")

    buckets = {
        "inbox": [],
        "clippings": [],
        "sources": [],
        "wiki": [],
        "context": [],
    }
    for directory in _candidate_directories(vault):
        relative = directory.relative_to(vault).as_posix()
        key = _normalized_name(directory.name)
        if key in {"inbox", "00inbox", "收集箱"}:
            buckets["inbox"].append(relative)
        if key in {"clipping", "clippings", "剪藏", "网页收藏"}:
            buckets["clippings"].append(relative)
        if key in {
            "source",
            "sources",
            "10sources",
            "资料",
            "资料库",
            "原始资料",
            "资源库",
            "收藏夹",
            "日记",
            "灵感库",
        }:
            buckets["sources"].append(relative)
        if key in {"wiki", "20wiki", "知识库", "ai知识库"}:
            buckets["wiki"].append(relative)
        if key in {
            "context",
            "30context",
            "个人上下文",
            "个人资料",
            "creatorprofile",
        }:
            buckets["context"].append(relative)

    return {
        "vault": str(vault.resolve()),
        "mode": mode,
        "has_obsidian_config": (vault / ".obsidian").is_dir(),
        "top_level": top_level,
        "candidates": buckets,
        "existing_adapters": {
            "AGENTS.md": (vault / "AGENTS.md").is_file(),
            "CLAUDE.md": (vault / "CLAUDE.md").is_file(),
        },
    }


def choose_layout(
    inspection: dict,
    *,
    inbox: str | None = None,
    clippings: str | None = None,
    sources: Iterable[str] | None = None,
    wiki: str | None = None,
    context: str | None = None,
) -> Layout:
    candidates = inspection["candidates"]
    existing = inspection["mode"] in {"existing", "managed"}

    selected_inbox = inbox or (
        candidates["inbox"][0] if existing and candidates["inbox"] else "00-Inbox"
    )
    selected_clippings = clippings or (
        candidates["clippings"][0]
        if existing and candidates["clippings"]
        else f"{selected_inbox}/Clippings"
    )
    selected_wiki = wiki or (
        candidates["wiki"][0] if existing and candidates["wiki"] else "20-Wiki"
    )
    selected_context = context or (
        candidates["context"][0]
        if existing and candidates["context"]
        else "30-Context"
    )
    supplied_sources = list(sources or [])
    source_candidates = [
        item
        for item in candidates["sources"]
        if not is_same_or_child(item, selected_wiki)
        and not is_same_or_child(item, selected_context)
        and not is_same_or_child(item, SYSTEM_PATH)
    ]
    selected_sources = supplied_sources or (
        source_candidates if existing and source_candidates else ["10-Sources"]
    )

    normalized_sources = tuple(
        dict.fromkeys(
            normalize_relative(item, "sources") for item in selected_sources
        )
    )
    layout = Layout(
        inbox=normalize_relative(selected_inbox, "inbox"),
        clippings=normalize_relative(selected_clippings, "clippings"),
        sources=normalized_sources,
        wiki=normalize_relative(selected_wiki, "wiki"),
        context=normalize_relative(selected_context, "context"),
    )
    validate_layout_boundaries(layout)
    return layout


def yaml_scalar(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_./\-\u4e00-\u9fff]+", value):
        return value
    return json.dumps(value, ensure_ascii=False)


def render_config(layout: Layout) -> str:
    sources = "\n".join(f"    - {yaml_scalar(item)}" for item in layout.sources)
    return (
        "schema_version: 2\n"
        "manager: obsidian-wiki-manager\n"
        "\n"
        "paths:\n"
        f"  inbox: {yaml_scalar(layout.inbox)}\n"
        f"  clippings: {yaml_scalar(layout.clippings)}\n"
        "  sources:\n"
        f"{sources}\n"
        f"  wiki: {yaml_scalar(layout.wiki)}\n"
        f"  context: {yaml_scalar(layout.context)}\n"
        f"  system: {yaml_scalar(layout.system)}\n"
        "\n"
        "permissions:\n"
        "  inbox: read_only\n"
        "  clippings: read_only\n"
        "  sources: read_only\n"
        "  wiki: read_write\n"
        "  context: confirm_before_write\n"
        "  system: controlled_write\n"
        "\n"
        "context:\n"
        "  mode: local\n"
        "  runtime_brief: null\n"
        "  route_mode: builtin\n"
        "  excluded_roots: []\n"
        "\n"
        "scan:\n"
        "  extensions:\n"
        "    - .md\n"
        "    - .txt\n"
        "    - .pdf\n"
        "    - .docx\n"
        "    - .html\n"
        "    - .htm\n"
        "    - .epub\n"
        "  excluded_files: []\n"
        "\n"
        "search:\n"
        "  additional_roots: []\n"
        "  product_roots: []\n"
        "  feishu_roots: []\n"
        "  excluded_roots: []\n"
    )


def _unquote(value: str) -> str:
    value = value.strip()
    if value.startswith(('"', "'")):
        return json.loads(value) if value.startswith('"') else value[1:-1]
    return value


def parse_config_paths(config: Path) -> Layout:
    if not config.is_file():
        raise VaultError(f"缺少配置：{config}")
    values: dict[str, object] = {"sources": []}
    in_paths = False
    list_key: str | None = None
    for raw_line in config.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip())
        if indent == 0:
            in_paths = stripped == "paths:"
            list_key = None
            continue
        if not in_paths:
            continue
        if indent == 2 and stripped.endswith(":"):
            list_key = stripped[:-1]
            values.setdefault(list_key, [])
            continue
        if indent == 2 and ":" in stripped:
            key, value = stripped.split(":", 1)
            values[key] = _unquote(value)
            list_key = None
            continue
        if indent >= 4 and stripped.startswith("- ") and list_key:
            current = values.setdefault(list_key, [])
            if isinstance(current, list):
                current.append(_unquote(stripped[2:]))

    required = ("inbox", "clippings", "sources", "wiki", "context", "system")
    missing = [key for key in required if not values.get(key)]
    if missing:
        raise VaultError(f"config.yaml 缺少 paths：{', '.join(missing)}")
    layout = Layout(
        inbox=normalize_relative(str(values["inbox"]), "inbox"),
        clippings=normalize_relative(str(values["clippings"]), "clippings"),
        sources=tuple(
            normalize_relative(str(item), "sources")
            for item in values["sources"]  # type: ignore[union-attr]
        ),
        wiki=normalize_relative(str(values["wiki"]), "wiki"),
        context=normalize_relative(str(values["context"]), "context"),
        system=normalize_relative(str(values["system"]), "system"),
    )
    validate_layout_boundaries(layout)
    return layout


def parse_scan_extensions(config: Path) -> tuple[str, ...]:
    if not config.is_file():
        raise VaultError(f"缺少配置：{config}")
    in_scan = False
    in_extensions = False
    extensions: list[str] = []
    for raw_line in config.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip())
        if indent == 0:
            in_scan = stripped == "scan:"
            in_extensions = False
            continue
        if not in_scan:
            continue
        if indent == 2:
            in_extensions = stripped == "extensions:"
            continue
        if indent >= 4 and in_extensions and stripped.startswith("- "):
            extension = _unquote(stripped[2:]).lower()
            extensions.append(
                extension if extension.startswith(".") else f".{extension}"
            )
    return tuple(dict.fromkeys(extensions))


def _parse_section_lists(
    config: Path, section: str, keys: tuple[str, ...]
) -> dict[str, list[str]]:
    if not config.is_file():
        raise VaultError(f"缺少配置：{config}")
    values = {key: [] for key in keys}
    in_section = False
    list_key: str | None = None
    for raw_line in config.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw_line) - len(raw_line.lstrip())
        if indent == 0:
            in_section = stripped == f"{section}:"
            list_key = None
            continue
        if not in_section:
            continue
        if indent == 2 and ":" in stripped:
            key, raw_value = stripped.split(":", 1)
            key = key.strip()
            list_key = key if key in values else None
            value = raw_value.strip()
            if list_key and value not in {"", "[]"}:
                raise VaultError(f"{section}.{key} 必须是路径列表")
            continue
        if indent >= 4 and stripped.startswith("- ") and list_key:
            values[list_key].append(_unquote(stripped[2:]))
    return values


def parse_search_paths(config: Path) -> SearchPaths:
    values = _parse_section_lists(
        config,
        "search",
        ("additional_roots", "product_roots", "feishu_roots", "excluded_roots"),
    )
    additional = tuple(
        dict.fromkeys(
            normalize_relative(item, "search.additional_roots")
            for item in values["additional_roots"]
        )
    )
    excluded = tuple(
        dict.fromkeys(
            normalize_relative(item, "search.excluded_roots")
            for item in values["excluded_roots"]
        )
    )
    products = tuple(
        dict.fromkeys(
            normalize_relative(item, "search.product_roots")
            for item in values["product_roots"]
        )
    )
    feishu = tuple(
        dict.fromkeys(
            normalize_relative(item, "search.feishu_roots")
            for item in values["feishu_roots"]
        )
    )
    for root in (*additional, *products, *feishu):
        if any(is_same_or_child(root, blocked) for blocked in excluded):
            raise VaultError(f"搜索目录位于排除区：{root}")
    return SearchPaths(
        additional_roots=additional,
        product_roots=products,
        feishu_roots=feishu,
        excluded_roots=excluded,
    )


def parse_context_paths(config: Path) -> ContextPaths:
    keys = (
        "query_files",
        "writing_files",
        "personal_files",
        "lint_files",
        "excluded_roots",
    )
    values = _parse_section_lists(config, "context", keys)

    def files(key: str) -> tuple[str, ...]:
        return tuple(
            dict.fromkeys(
                normalize_relative(item, f"context.{key}") for item in values[key]
            )
        )

    return ContextPaths(
        query_files=files("query_files"),
        writing_files=files("writing_files"),
        personal_files=files("personal_files"),
        lint_files=files("lint_files"),
        excluded_roots=tuple(
            dict.fromkeys(
                normalize_relative(item, "context.excluded_roots")
                for item in values["excluded_roots"]
            )
        ),
    )


def parse_context_route_mode(config: Path) -> str:
    route_mode = "builtin"
    active = False
    for raw_line in config.read_text(encoding="utf-8").splitlines():
        stripped = raw_line.strip()
        indent = len(raw_line) - len(raw_line.lstrip())
        if indent == 0:
            active = stripped == "context:"
            continue
        if active and indent == 2 and stripped.startswith("route_mode:"):
            value = stripped.split(":", 1)[1].strip().strip('"').strip("'")
            if value:
                route_mode = value
            break
    if route_mode not in {"builtin", "configured"}:
        raise VaultError(f"不支持的 context.route_mode：{route_mode}")
    return route_mode


def parse_scan_excluded_files(config: Path) -> tuple[str, ...]:
    values = _parse_section_lists(config, "scan", ("excluded_files",))
    return tuple(
        dict.fromkeys(
            normalize_relative(item, "scan.excluded_files")
            for item in values["excluded_files"]
        )
    )


def validate_vault(vault: Path) -> dict:
    vault = vault.expanduser().resolve()
    missing: list[str] = []
    warnings: list[str] = []
    config_path = vault / SYSTEM_PATH / "config.yaml"
    if not config_path.is_file():
        return {
            "valid": False,
            "vault": str(vault),
            "missing": [f"{SYSTEM_PATH}/config.yaml"],
            "warnings": [],
        }

    try:
        layout = parse_config_paths(config_path)
        context_paths = parse_context_paths(config_path)
        context_route_mode = parse_context_route_mode(config_path)
    except VaultError as exc:
        return {
            "valid": False,
            "vault": str(vault),
            "missing": [],
            "warnings": [str(exc)],
        }

    required_directories = [
        layout.inbox,
        layout.clippings,
        *layout.sources,
        f"{layout.wiki}/Sources",
        f"{layout.wiki}/Concepts",
        f"{layout.wiki}/Topics",
        layout.context,
        f"{layout.system}/Rules",
        f"{layout.system}/State",
        f"{layout.system}/Templates",
    ]
    required_files = [
        "首页.md",
        "AGENTS.md",
        "CLAUDE.md",
        f"{layout.wiki}/index.md",
        f"{layout.system}/README.md",
        f"{layout.system}/config.yaml",
        f"{layout.system}/State/sources.jsonl",
        f"{layout.system}/State/triage.jsonl",
        f"{layout.system}/State/operations.md",
        f"{layout.system}/State/migrations.jsonl",
        f"{layout.system}/version.json",
        f"{layout.system}/{TAG_TAXONOMY_FILE}",
        *(f"{layout.system}/Rules/{name}" for name in RULE_FILES),
        *(f"{layout.system}/Templates/{name}" for name in TEMPLATE_FILES),
    ]
    if context_route_mode == "builtin":
        required_files.extend(
            f"{layout.context}/{name}" for name in CONTEXT_FILES
        )
    else:
        configured_context_files = dict.fromkeys(
            (
                *context_paths.query_files,
                *context_paths.writing_files,
                *context_paths.personal_files,
                *context_paths.lint_files,
            )
        )
        required_files.extend(
            f"{layout.context}/{name}" for name in configured_context_files
        )

    for relative in required_directories:
        target = safe_target(vault, relative)
        if not target.is_dir():
            missing.append(relative)
    for relative in required_files:
        target = safe_target(vault, relative)
        if not target.is_file():
            missing.append(relative)

    if (vault / ".ai-wiki").exists():
        warnings.append("发现不推荐的隐藏目录 .ai-wiki")

    return {
        "valid": not missing,
        "vault": str(vault),
        "missing": sorted(missing),
        "warnings": warnings,
    }
