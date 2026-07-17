#!/usr/bin/env python3
"""Audit freshness risks in the managed AI-Wiki without changing page content."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from report_common import write_system_report
from vault_common import SYSTEM_PATH, VaultError, parse_config_paths, safe_target
from wiki_common import WikiPage, collect_pages


EXPLICIT_SIGNALS = (
    "具有时效性",
    "可能随软件版本变化",
    "可能随版本变化",
    "使用前重新验证",
    "使用时应查看最新",
    "采用前需要重新验证",
    "正式采用前要重新验证",
    "需要重新测试",
    "需要重新验证",
    "可能已经变化",
    "可能过时",
)
DYNAMIC_SIGNALS = (
    "api 字段",
    "模型名称",
    "产品入口",
    "功能入口",
    "接口权限",
    "ip 白名单",
    "平台规则",
    "价格",
    "收费",
    "额度",
    "支付",
    "部署",
    "插件",
    "命令",
    "政策",
)
VALID_FRESHNESS = {"stable", "review", "volatile"}


def parse_date(value: object, field: str) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise VaultError(f"{field} 必须是 YYYY-MM-DD：{raw}") from exc


def page_risk(page: WikiPage, as_of: date) -> dict | None:
    freshness = str(page.metadata.get("freshness", "")).strip().lower()
    if freshness and freshness not in VALID_FRESHNESS:
        return {
            "path": page.relative,
            "title": page.title,
            "type": page.page_type,
            "risk": "Medium",
            "status": "invalid-metadata",
            "reasons": [f"freshness 值无效：{freshness}"],
            "last_verified": None,
            "review_after": None,
            "suggestion": "将 freshness 改为 stable、review 或 volatile",
        }
    last_verified = parse_date(page.metadata.get("last_verified"), f"{page.relative}.last_verified")
    review_after = parse_date(page.metadata.get("review_after"), f"{page.relative}.review_after")
    folded = re.sub(r"\s+", " ", page.text.casefold())
    explicit = [signal for signal in EXPLICIT_SIGNALS if signal in folded]
    dynamic = [signal for signal in DYNAMIC_SIGNALS if signal in folded]
    reasons: list[str] = []
    risk = ""
    status = ""
    suggestion = ""

    if review_after and review_after <= as_of:
        risk, status = "High", "overdue"
        reasons.append(f"review_after 已到期：{review_after.isoformat()}")
        suggestion = "重新核验关键结论；确认后更新 last_verified 与 review_after"
    elif last_verified and freshness == "volatile" and (as_of - last_verified).days > 90:
        risk, status = "High", "overdue"
        reasons.append(f"volatile 页面距上次核验 {(as_of - last_verified).days} 天")
        suggestion = "优先重新核验产品、接口或平台事实"
    elif last_verified and freshness == "review" and (as_of - last_verified).days > 180:
        risk, status = "Medium", "review-due"
        reasons.append(f"review 页面距上次核验 {(as_of - last_verified).days} 天")
        suggestion = "核验仍然有效后刷新验证日期"
    elif not last_verified and explicit:
        risk, status = "Medium", "unverified"
        reasons.append(f"页面主动声明时效风险：{', '.join(explicit[:3])}")
        suggestion = "在正式采用前核验；确认后记录 last_verified"
    elif not last_verified and freshness == "volatile":
        risk, status = "Medium", "unverified"
        reasons.append("freshness=volatile 但没有 last_verified")
        suggestion = "核验动态事实并记录验证日期"
    elif not last_verified and len(dynamic) >= 2:
        risk, status = "Low", "review-candidate"
        reasons.append(f"包含多个高变化信号：{', '.join(dynamic[:4])}")
        suggestion = "由 AI 判断是否需要标为 review 或 volatile"
    elif review_after and 0 < (review_after - as_of).days <= 30:
        risk, status = "Low", "due-soon"
        reasons.append(f"将在 {(review_after - as_of).days} 天后到期")
        suggestion = "排入下一次核验清单"
    else:
        return None

    if explicit and status not in {"unverified"}:
        reasons.append(f"时效声明：{', '.join(explicit[:3])}")
    return {
        "path": page.relative,
        "title": page.title,
        "type": page.page_type,
        "risk": risk,
        "status": status,
        "reasons": reasons,
        "last_verified": last_verified.isoformat() if last_verified else None,
        "review_after": review_after.isoformat() if review_after else None,
        "suggestion": suggestion,
    }


def render_report(as_of: date, total: int, items: list[dict]) -> str:
    counts = Counter(item["risk"] for item in items)
    status_counts = Counter(item["status"] for item in items)
    rows = "\n".join(
        "| `{path}` | {risk} | {status} | {reason} | {suggestion} |".format(
            path=item["path"],
            risk=item["risk"],
            status=item["status"],
            reason="；".join(item["reasons"]).replace("|", "\\|"),
            suggestion=item["suggestion"].replace("|", "\\|"),
        )
        for item in items
    ) or "| — | — | — | 没有发现时效风险 | — |"
    return f"""# 知识时效性报告

> 报告只识别需要核验的候选，不代表页面已经过时，也不会自动修改 Wiki。

## 摘要

- 检查日期：{as_of.isoformat()}
- 扫描页面：{total}
- 待核验页面：{len(items)}
- High：{counts['High']}
- Medium：{counts['Medium']}
- Low：{counts['Low']}
- 已到期：{status_counts['overdue']}
- 未记录验证：{status_counts['unverified']}

## 待核验清单

| 页面 | 风险 | 状态 | 证据 | 建议 |
|---|---|---|---|---|
{rows}

## 使用边界

- 文件创建较早不等于知识过时。
- 稳定概念默认不要求周期性核验。
- 只有官方信息、真实测试或可靠来源才能完成核验。
- 修订正文、标记过时或新增验证日期前必须获得用户确认。
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="只读检查 AI-Wiki 中可能过时或未验证的知识")
    parser.add_argument("vault", type=Path)
    parser.add_argument("--as-of", help="检查日期 YYYY-MM-DD；默认今天")
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args()
    try:
        as_of = parse_date(args.as_of, "as_of") if args.as_of else date.today()
        assert as_of is not None
        vault = args.vault.expanduser().resolve()
        layout = parse_config_paths(vault / SYSTEM_PATH / "config.yaml")
        pages = collect_pages(safe_target(vault, layout.wiki))
        items = [item for page in pages if (item := page_risk(page, as_of))]
        priority = {"High": 0, "Medium": 1, "Low": 2}
        items.sort(key=lambda item: (priority[item["risk"]], item["path"].casefold()))
        content = render_report(as_of, len(pages), items)
        status, changed, target = write_system_report(
            vault, layout.system, "知识时效性报告.md", content, args.write
        )
        counts = Counter(item["risk"] for item in items)
        report = {
            "status": status,
            "as_of": as_of.isoformat(),
            "scanned": len(pages),
            "count": len(items),
            "counts": {key: counts[key] for key in ("High", "Medium", "Low")},
            "items": items,
            "report": target,
            "writes": [target] if changed else [],
            "wiki_pages_modified": 0,
        }
        code = 0
    except (VaultError, OSError, UnicodeDecodeError) as exc:
        report = {"status": "error", "error": str(exc), "writes": []}
        code = 2
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"状态：{report['status']}")
        print(f"待核验：{report.get('count', 0)}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
