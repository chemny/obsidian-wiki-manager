# 知识时效性检查（Freshness）

## 目标

找出 AI-Wiki 中可能需要重新验证的动态事实。报告只是候选清单，不把“文件较旧”直接等同于“结论过时”。

## 运行

```bash
python3 scripts/audit_freshness.py "/path/to/Vault" --json
python3 scripts/audit_freshness.py "/path/to/Vault" --write --json
```

- 默认只扫描 `paths.wiki`，不读取 Products、飞书、Context、Inbox 或 Sources 原文。
- 预览不写入；`--write` 只更新 `90-Wiki-Manager/Reports/知识时效性报告.md`。
- 不自动修改页面、不访问互联网、不把报告候选当成已经过时。

## 可选页面字段

```yaml
freshness: stable | review | volatile
last_verified: YYYY-MM-DD
review_after: YYYY-MM-DD
```

- `stable`：稳定概念或方法论，通常不需要周期复核。
- `review`：规则、产品能力或实践判断，建议约 180 天检查一次。
- `volatile`：价格、API、模型、平台入口和政策等，建议约 90 天检查一次。
- `last_verified` 只能在完成真实核验后填写。
- `review_after` 到期只表示需要检查，不表示结论必然错误。

## 处理流程

1. 生成报告，优先查看 High，再查看 Medium。
2. AI 阅读页面和真实来源，区分稳定原则与动态事实。
3. 需要外部核验时优先使用官方来源；不得仅凭搜索摘要更新结论。
4. 向用户说明原结论、核验证据、建议更新和影响页面。
5. 用户确认后修改 Wiki，使用 `record_update.py` 登记 supplement、revision 或 stale。
6. 重新运行时效报告、引用校验和 Lint。

## 边界

- 不扫描历史只读区来制造大批过时警告。
- 不因页面年龄自动降级稳定知识。
- 不把 `updated` 当作已完成事实核验；只认明确的 `last_verified`。
- 不自动删除历史结论；失效内容保留语境并指向当前结论。
