# 标签与知识关联（Enrichment）

## 目标

让新生成或更新的 AI-Wiki 页面复用统一标签，并连接到真实存在的相关知识。不要修改 Inbox、Sources、历史只读区、Products、Context、飞书知识库或排除目录。

## 页面契约

- 每页使用 `tag-taxonomy.json` 中 2 至 5 个标签。
- 必须包含一个 `类型/` 标签和至少一个 `主题/` 标签。
- 优先复用现有标签；新标签先修改词表并展示预览。
- 关系写入 `OWM:RELATIONS` 受控区块，不改写区块外人工正文。
- 只链接真实存在且唯一可解析的 AI-Wiki 页面。
- 普通单向 Wikilink 已由 Obsidian 自动形成 Backlink；只有明确的上下位或对比关系才需要在两个页面分别显式展示。

## 工作流

1. 使用 `build_relation_context.py` 生成标签建议和关系候选，命令只读。
2. AI 根据页面语义选择标签、目标页面和关系类型，生成 proposal JSON。
3. 使用 `apply_enrichment.py --proposal <file> --json` 预览。
4. 确认所有目标都位于 `paths.wiki`、标签合法且链接可解析。
5. 使用 `--write` 原子更新 frontmatter 与受控关系区块。
6. 运行 managed Lint；重复执行相同 proposal 必须 unchanged。

## Proposal 格式

```json
{
  "pages": [
    {
      "page": "Concepts/自生长知识库.md",
      "tags": ["类型/概念", "主题/知识管理"],
      "relations": [
        {"target": "Concepts/Agent-Skill能力封装", "type": "相关方法"}
      ]
    }
  ]
}
```

脚本不负责语义判断，只负责边界、词表、链接、幂等性与确定性写入。
