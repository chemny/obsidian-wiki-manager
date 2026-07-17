---
name: obsidian-wiki-manager
description: >-
  在 Obsidian 中建立、接入和持续管理由 AI 维护的个人 Wiki，支持 Codex 与 Claude Code。
  用于初始化或整理 Obsidian Vault、处理 Inbox 与 Clippings、摄入长期资料、查询和沉淀知识、
  更新概念与专题、自动补充受控标签和知识关联、调用个人上下文、维护索引、检查断链与过时内容。用户提到 Obsidian Wiki、
  AI 知识库、资料整理、知识查询、知识更新或知识库体检时使用。Use this skill when the user needs Obsidian AI Wiki setup,
  knowledge ingestion, retrieval, maintenance, health checks, relationship enrichment, project feedback, or freshness audits.
metadata:
  version: "1.4.0"
---

# Obsidian Wiki Manager

将 Obsidian Vault 视为可持续维护的知识系统。保留用户原始资料，由 AI 增量构建 Wiki；不要把本 Skill 当作普通文件整理器或一次性摘要工具。

## 核心结构

使用五个功能区：

- `00-Inbox/`：高频输入与 `Clippings/`，用户拥有，AI 只读。
- `10-Sources/`：用户确认长期保留的原始资料，AI 只读。
- `20-Wiki/`：来源摘要、概念、专题和索引，AI 维护。
- `30-Context/`：个人档案、写作风格、受众和偏好，按任务选择性读取。
- `90-Wiki-Manager/`：配置、规则、状态、日志和页面模板。

根目录中的 `AGENTS.md` 与 `CLAUDE.md` 只作为平台入口，共同加载 `90-Wiki-Manager/` 中的同一套规则。不要复制两套业务规则。

完整目录、空白 Vault 与已有 Vault 的处理方式见 [architecture.md](references/architecture.md)。

## 初始化与接入

先运行只读检查，再预览并执行：

```bash
python3 scripts/inspect_vault.py "/path/to/Vault"
python3 scripts/init_vault.py "/path/to/Vault" --dry-run
python3 scripts/init_vault.py "/path/to/Vault"
python3 scripts/validate_structure.py "/path/to/Vault"
```

- 始终先使用 `--dry-run` 展示新增项与冲突。
- 空白 Vault 使用默认五区结构。
- 已有 Vault 自动识别候选路径，也可用 `--inbox`、`--clippings`、`--source`、`--wiki` 和 `--context` 明确映射。
- 不覆盖内容不同的已有文件；发现冲突时在任何写入前停止。
- 重复运行初始化应保持幂等。
- 已初始化 Vault 的路径变更留给后续迁移流程，不通过 init 静默修改。

## 工作原则

1. 先定位 Vault，读取现有 `AGENTS.md`、`CLAUDE.md`、`90-Wiki-Manager/config.yaml` 和相关规则。
2. 在任何写入前读取 [permissions.md](references/permissions.md)，确认目录归属和确认点。
3. 将用户语言映射为工作流：
   - “整理新资料、处理 Clippings、摄入笔记” → [ingest.md](references/ingest.md)
   - “查知识库、根据我的资料回答” → [query.md](references/query.md)
   - “更新知识、同步新旧结论、刷新索引” → [update.md](references/update.md)
   - “覆盖情况、知识缺口、专题候选” → [coverage.md](references/coverage.md)
   - “复盘项目、把实践经验沉淀到 Wiki” → [product-feedback.md](references/product-feedback.md)
   - “检查知识是否过时、查看知识保质期” → [freshness.md](references/freshness.md)
   - “检查知识库、健康度检查、查断链” → [lint.md](references/lint.md)
   - “升级、迁移、备份、恢复、修复知识库” → [migration.md](references/migration.md)
4. 只加载当前工作流需要的参考文件；不要无条件加载全部规则或个人上下文。
5. 让每条可沉淀结论都能追溯到真实来源文件。
6. 对初始化、批量摄入、结构调整、Context 修改、规则升级和修复操作先展示预览并等待确认。
7. 查询默认只读；只有用户确认归档后才写回 Wiki。
8. Lint 默认只报告；只有用户确认修复后才修改文件。

## 标签与知识关联

创建或更新 AI-Wiki 页面时读取 [enrichment.md](references/enrichment.md)。先使用 `build_relation_context.py` 生成只读候选，再让 AI 选择标签和关系，最后使用 `apply_enrichment.py` 预览并受控写入。

- 只修改 `paths.wiki`，不修改原始资料、历史只读区、Products、Context 或排除目录。
- 标签必须来自 Vault 的 `tag-taxonomy.json`，每页 2 至 5 个。
- 关系只写入 `OWM:RELATIONS` 受控区块；普通 Wikilink 由 Obsidian 自动形成 Backlink。
- 新标签、批量改写旧页面或显式双向关系先展示预览。

## 普通用户统一入口

用户不需要记脚本。将下面三句话直接映射为完整工作流：

- “更新知识库” → 准备扫描、处理队列中的已选中或待确认资料、重建索引并体检。
- “查询知识库：……” → 只读检索并标出真实来源。
- “知识库体检” → 只生成报告，不自动修复。
- “复盘这个项目并更新知识库” → 只读分析指定 Products 文件，先生成实践候选报告，确认后再更新 Wiki。
- “检查知识时效性” → 只生成待核验报告，不自动判断为过时或修改正文。

“更新知识库”开始时先运行统一准备入口：

```bash
python3 scripts/update_wiki.py "/path/to/Vault" --json
```

根据报告处理需要语义判断的资料。AI 完成来源摘要、Concept、Topic、引用校验和状态提交后，再运行统一收尾入口：

```bash
python3 scripts/update_wiki.py "/path/to/Vault" --stage finalize --write --json
```

- 准备阶段严格只读，聚合变化扫描、队列状态、索引预览和 Lint。
- 收尾阶段只负责重建确定性索引并复查状态，不替代 AI 理解资料正文。
- 如果存在 pending 资料，先报告并询问是否选择；不要把所有新文件自动摄入。
- 对用户仍表现为一句“更新知识库”，两阶段是 Skill 内部的安全执行机制。

## 查询与 Context

查询按以下确定性顺序运行：

```bash
python3 scripts/resolve_context.py "/path/to/Vault" --task query --json
python3 scripts/search_wiki.py "/path/to/Vault" "查询词" --json
python3 scripts/validate_citations.py "/path/to/Vault" --file "待校验.md" --json
```

- 普通查询和 Lint 不加载 Context。
- 写作使用 `--task writing`；个人判断使用 `--task personal`。
- 已有 Vault 可将 `context.route_mode` 设为 `configured`，并通过各任务的 `*_files` 列表只加载真实存在的 Context 文件。
- `context.excluded_roots` 中的凭证或私密目录不得被任务路由加载。
- 查询默认只读。用户确认归档后，先预览 `record_query.py`，再使用 `--write` 创建 Topic。
- 归档草稿必须记录 `query`、`context_used` 和至少一个真实 Wiki 引用。
- 大型已有 Vault 可在 `search.additional_roots` 中声明历史知识目录；这些目录只参与检索，不获得 Wiki 写权限。
- 产品或实践问题使用 `--scope products`，只增加 `search.product_roots`。
- 飞书或课程问题使用 `--scope feishu`，只增加 `search.feishu_roots`；不得修改飞书正文。
- 只有用户明确要求全库深度查询时才使用 `--scope all`，并按来源范围分组说明。
- `search.excluded_roots` 是硬排除边界。搜索不得进入凭证、日志、旧系统或用户明确保护的目录。

## 知识覆盖与专题候选

先生成只读覆盖地图，再决定是否扩大摄入或创建专题：

```bash
python3 scripts/audit_knowledge_coverage.py "/path/to/Vault" --json
python3 scripts/build_topic_candidates.py "/path/to/Vault" --json
```

- 只有用户要求保留报告时才使用 `--write`，报告写入 `90-Wiki-Manager/Reports/`。
- 专题候选不等于正式 Topic；必须围绕明确问题检查证据、重复和冲突。
- 不为了提高覆盖率批量摄入飞书、Products 或全部历史 Wiki。

## Products 实践回流

Products 默认只读，且只处理用户明确指定的单个项目文件：

```bash
python3 scripts/prepare_product_feedback.py "/path/to/Vault" --product "30-Products/example.md" --json
```

- 先生成预览；只有用户要求保留候选报告时才使用 `--write`。
- AI 按新增知识、补充证据、修正旧结论、重复内容和项目个例完成语义判断。
- 候选报告不等于授权写入 Wiki；重要更新仍需用户确认。
- 确认后复用 `record_update.py` 登记更新，不另建平行状态系统。
- 不全量扫描 Products，不修改 Products，不读取飞书或无关 Context。

## 更新与体检

来源发生变化后先生成影响报告：

```bash
python3 scripts/analyze_impact.py "/path/to/Vault" --source "10-Sources/example.md" --change-type revision --json
```

AI 完成并验证正文更新后，使用 `record_update.py` 预览并记录更新类型。脚本只追踪引用关系和记录操作，不替代 AI 的语义判断。

Lint 始终只读：

```bash
python3 scripts/lint_wiki.py "/path/to/Vault" --json
```

大型已有 Vault 使用 `--scope managed|legacy|system|all` 分开检查。`managed` 执行严格页面规则，`legacy` 只做高置信宽松检查，`system` 检查运行机制；所有范围都必须遵守配置中的排除目录。

发现问题时先报告位置、证据、影响与建议；不要自动修复。

知识时效性检查使用独立的只读入口：

```bash
python3 scripts/audit_freshness.py "/path/to/Vault" --json
```

- 只扫描受管 AI-Wiki，不读取 Products、飞书、Context 或原始资料。
- 将页面中的时效声明、验证日期和复核日期转换为待核验候选。
- 只有用户要求保留报告时才使用 `--write`；报告不等于正文修改授权。
- 核验后的正文更新继续遵守 [freshness.md](references/freshness.md) 和 `record_update.py` 的确认流程。

## 版本、迁移与恢复

先只读检查，再决定是否迁移：

```bash
python3 scripts/check_upgrade.py "/path/to/Vault" --json
python3 scripts/migrate_vault.py "/path/to/Vault" --backup "/path/to/backup.zip" --json
```

- `check_upgrade.py` 不写入，区分需要升级、当前版本和本地规则变化。
- `migrate_vault.py` 默认只预览；使用 `--write` 时先创建校验备份。
- 不覆盖本地修改过的规则，不通过迁移移动原始资料或 Wiki 页面。
- 备份默认使用 `managed` 范围；只有用户明确要求时才使用 `full`。

恢复与有限修复：

```bash
python3 scripts/restore_backup.py "/path/to/Vault" "/path/to/backup.zip" --json
python3 scripts/repair_vault.py "/path/to/Vault" --backup "/path/to/pre-repair.zip" --json
```

- 两者默认只预览；写入必须显式使用 `--write`。
- 恢复前校验清单、路径、大小和 SHA-256；不要删除备份外的文件。
- 修复只创建缺失的确定性系统文件并重建 OWM 受控索引。
- 断链、冲突、合并、来源缺失和用户规则不属于自动修复范围。

## 增量摄入

按以下顺序执行，不要跳过哈希与页面验证：

```bash
python3 scripts/scan_changes.py "/path/to/Vault"
```

1. 根据扫描结果读取 new、changed、moved 或 failed 来源。
2. 按 [ingest.md](references/ingest.md) 生成或更新来源摘要、Concept 与必要的 Topic。
3. 确认来源摘要写入正确的 `source_path` 和 `source_hash`。
4. 先运行 `record_ingest.py --dry-run`，再提交处理状态。
5. 预览 `rebuild_index.py`，确认后使用 `--write` 更新索引。
6. 再次扫描；已提交且未变化的来源应显示 unchanged。

目录导航页等非资料文件应通过 `scan.excluded_files` 精确排除；不要为了排除扫描而移动或修改原文件。

状态字段和转移规则见 [state-schema.md](references/state-schema.md)。

## 三层所有权

- Raw Sources：`00-Inbox/` 与 `10-Sources/`。读取但不修改、移动、重命名或删除。
- AI Wiki：`20-Wiki/`。可以创建和更新，但不得删除来源证据或静默覆盖冲突。
- Schema：本 Skill 的通用规则与 Vault 的 `90-Wiki-Manager/` 专属规则。Vault 规则决定实际路径和本地约定。

`30-Context/` 是受控上下文层：读取范围由任务决定，写入必须确认。若存在外部 Creator Profile，将编译后的运行摘要作为唯一接口，不在 Obsidian 中复制另一套个人资料。

## 当前阶段边界

当前版本已提供 Vault 检查、安全初始化、结构验证、内容哈希扫描、摄入状态提交、受控索引重建、任务级 Context 路由、本地 Wiki 搜索、引用校验、受控查询归档、更新影响分析、Products 实践回流候选报告、知识时效候选报告、更新记录、只读 Lint、Schema 版本检查、校验备份、受控恢复、Schema 迁移和有限确定性修复。来源摘要、Concept、Topic、实践候选、时效判断、答案和更新差异的语义理解仍由 AI 按规则完成；脚本不自动生成或改写知识正文。尚未提供语义自动修复、向量检索或后台自动化。`update_wiki.py` 是用户触发的一键编排入口，不是后台监控服务。

已有 Vault 的候选资料可用 `triage_sources.py` 标记为 selected、deferred、excluded 或恢复 pending；队列决定不修改原文件。普通用户可运行 `wiki_status.py` 查看已处理、待判断、暂缓、排除、Wiki 页面数量和系统健康状态。

Vault 输出模板位于 `assets/vault/`。初始化器复制这些模板，并把 `references/` 中的运行规则安装到 `90-Wiki-Manager/Rules/`。

## 汇报格式

每次操作结束时说明：

- 读取了哪些来源与上下文。
- 创建或更新了哪些 Wiki 页面。
- 哪些内容被跳过以及原因。
- 是否修改了状态、索引或系统规则。
- 验证是否通过。
- 下一步是否需要用户确认。
