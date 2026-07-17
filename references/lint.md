# 知识库体检（Lint）

## 默认行为

只读检查并生成报告。不要自动修复。

运行：

```bash
python3 scripts/lint_wiki.py "/path/to/Vault"
python3 scripts/lint_wiki.py "/path/to/Vault" --json
python3 scripts/lint_wiki.py "/path/to/Vault" --format markdown
```

大型已有 Vault 使用分区体检：

```bash
python3 scripts/lint_wiki.py "/path/to/Vault" --scope managed --json
python3 scripts/lint_wiki.py "/path/to/Vault" --scope legacy --json
python3 scripts/lint_wiki.py "/path/to/Vault" --scope system --json
python3 scripts/lint_wiki.py "/path/to/Vault" --scope all --json
```

- `managed`：只报告 AI 管理区的严格页面问题，不把尚未安装的系统文件混入内容报告。
- `legacy`：只对 `search.additional_roots` 做宽松检查，不要求 frontmatter、来源字段、索引或统一模板。
- `system`：只报告平台入口、Rules、版本和状态机制问题。
- `all`：合并三个范围。`search.excluded_roots` 始终不进入历史检查。

发现问题时退出码为 1；工具错误时为 2。无论输出格式如何，Lint 都不修改 Vault。

## 检查项

- 断裂 Wikilink。
- 没有入链的孤岛 Wiki 页。
- 重复概念、别名冲突和疑似同义页。
- 缺少真实来源的关键结论。
- 新资料已出现但相关页面未更新。
- 来源互相矛盾但 Wiki 未标注。
- 空页面、只有标题的页面或模板残留。
- 缺少类型或主题标签、标签不在词表、标签数量异常。
- 关系受控区块缺失、重复或标记不完整。
- index 缺项、重复项或指向不存在页面。
- Inbox 与 Sources 的处理状态和实际文件不一致。
- Context 存在重复来源或多份互相漂移的个人资料。
- AGENTS、CLAUDE、config 与 Rules 的路径不一致。
- 来源摘要缺少 `source_path` 或 `source_hash`。
- 原始来源不存在，或来源哈希变化而摘要尚未更新。
- Concept 没有 Sources 引用，Topic 没有有效引用。
- 空 Wikilink、同名歧义链接和模板占位符。
- Wiki 页面未被其他页面或索引引用。

历史区宽松检查只报告空页面、重复标题或别名，以及目标使用完整配置路径但确实不存在的链接。普通短链接不直接判为断链，以减少旧库误报。

## 报告格式

按严重程度分组：

- Critical：可能破坏原始资料、权限或系统运行。
- High：断链、状态错误、规则入口失效。
- Medium：过时、冲突、重复与缺少来源。
- Low：索引、格式和内容完整性建议。

每项给出位置、证据、影响和建议修复方式。

## 修复

用户确认后才执行修复。删除、合并、重命名和批量重建索引需要单独确认。修复完成后重新运行相关检查并报告前后差异。

`lint_wiki.py` 当前只报告，不提供自动修复参数。修复由 AI 根据具体问题生成预览后执行。
