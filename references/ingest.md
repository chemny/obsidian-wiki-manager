# 整理资料（Ingest）

## 输入范围

- `00-Inbox/`：未筛选的新资料。
- `00-Inbox/Clippings/`：网页收藏，不自动转存。
- `10-Sources/`：用户长期保存的原始资料。

读取实际 Vault 的 `90-Wiki-Manager/config.yaml`，不要假定目录一定使用默认名称。

`scan.excluded_files` 用于排除目录导航页或其他明确不应摄入的文件。排除只影响扫描候选，不删除、不移动也不修改原文件。

## 确定性工具顺序

1. 运行 `scripts/scan_changes.py`，只读获取变化清单和当前哈希。
2. AI 读取候选来源并生成 Wiki 页面。
3. 运行 `scripts/record_ingest.py --dry-run` 检查来源、哈希和页面关联。
4. 用户已确认本批写入后，运行 `record_ingest.py` 提交状态。
5. 运行 `scripts/rebuild_index.py` 预览索引，再使用 `--write` 写入受控区。
6. 重新扫描，确认已处理来源为 unchanged。

状态格式与 new、changed、moved、missing、failed、unchanged 定义见 `state-schema.md`。

## 候选队列

先用 `wiki_status.py` 查看整体状态，再用 `triage_sources.py` 对候选资料做 selected、deferred、excluded 或 pending 决定。队列命令默认只预览，写入必须显式使用 `--write`。暂缓和排除只记录管理决定，不移动、不改写来源；已经 processed 的资料不能重新进入待处理队列。

## 单条整理

1. 读取指定来源及必要附件。
2. 提炼核心内容、证据、概念和潜在冲突。
3. 生成或更新 `paths.wiki/Sources/` 中的来源摘要。
4. 搜索相关概念页，判断新建、合并、标记冲突或跳过。
5. 仅在需要跨来源综合时创建或更新 Topic。
6. 按 `enrichment.md` 生成标签和知识关系预览。
7. 展示待创建、待更新与跳过清单。
8. 用户确认后写入 Wiki。
9. 确认来源摘要 frontmatter 的 `source_path` 与 `source_hash` 正确。
10. 用 `record_ingest.py` 提交处理状态和操作记录。
11. 预览并重建 `index.md` 的受控区。
12. 验证标签、链接、来源和原始资料未改变。

## 批量整理

1. 先生成变化清单，不直接写入。
2. 按新文件、已修改、疑似移动、缺失和失败分类。
3. 对候选概念做去重和别名匹配。
4. 展示预计影响的来源摘要、概念与专题。
5. 用户确认批次后执行。
6. 单个来源失败时记录失败，不让整个批次留下不明状态。

## 内容规则

- 来源摘要忠实说明来源，不把推断写成事实。
- 概念页综合多个来源，不复制长段原文。
- 引用使用真实存在的 Obsidian 链接或明确路径。
- 同一内容再次处理应保持幂等，不重复追加相同段落。
- 新证据与旧结论冲突时同时保留来源，并交给 Update 规则处理。
- 不因处理完成而移动或重写原始文件。
- 不直接手工追加 `sources.jsonl`；使用记录脚本原子更新。
- 不把图片等未配置扩展名的附件当作独立来源。
- 不从 `search.additional_roots`、`search.product_roots` 或 `search.feishu_roots` 自动摄入；这些目录只用于相应查询路由。
- 不读取或摄入 `search.excluded_roots` 中的任何内容。

## 页面模板

- 来源摘要：`assets/vault/90-Wiki-Manager/Templates/source-summary.md`
- 概念：`assets/vault/90-Wiki-Manager/Templates/concept.md`
- 专题：`assets/vault/90-Wiki-Manager/Templates/topic.md`

## 结果汇报

报告处理来源数、新建页、更新页、跳过项、冲突项、失败项和验证结果。
