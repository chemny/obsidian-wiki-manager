# Obsidian Wiki Manager

[English](./README.md) | 中文

Obsidian Wiki Manager 是一个帮助普通用户安全建立、接入、查询并持续维护 Obsidian AI Wiki 的 Agent Skill。它把零散笔记和网页收藏整理成可追溯的知识，同时通过明确的目录所有权保护原始资料、个人上下文、项目文件和敏感目录。

它既适合空白 Vault，也适合已经使用多年的知识库。用户可以先查看初始化预览，再选择性摄入资料，形成来源摘要、概念和专题，补充受控标签与知识关联，检查知识库健康状况，并发现可能需要重新验证的动态知识。

## 适合谁使用？

- 希望 AI 维护知识库，但不愿让 AI 随意改动原始文件的 Obsidian 用户
- 希望用 Codex 或 Claude Code 建立稳定知识管理流程的用户
- 需要让文章、研究、课程或产品知识可追溯到真实来源的创作者和研究者
- 已经有复杂目录，不希望重新调整一级目录的知识库用户

## 它能做什么？

Skill 会把知识库分成不同的所有权区域：Inbox 和 Sources 由用户拥有，AI 默认只读；AI 只维护配置指定的 Wiki；个人 Context 按任务调用；规则、状态和报告保存在可见的 Wiki Manager 目录中。

所有重要流程都先预览。脚本负责路径校验、内容哈希、状态跟踪、索引重建、引用检查和健康报告等确定性工作；是否摄入资料、是否修订旧结论、是否创建专题等语义判断仍由 Agent 完成。

## 核心能力

| 能力 | 它能帮你做什么 |
|---|---|
| 安全初始化与接入 | 检查空白或已有 Vault，先展示变更方案，只创建缺失结构，不覆盖冲突文件 |
| 增量摄入 | 通过内容哈希识别新增、修改、移动和缺失资料，只处理用户选中的内容 |
| 可追溯 AI Wiki | 建立来源摘要、概念、专题和索引，并保留真实证据路径 |
| 知识查询 | 优先搜索受管 Wiki，按需扩大到配置的 Products 或飞书只读范围，并校验引用 |
| 标签与知识关联 | 使用受控标签和显式关系连接知识，不修改原始资料 |
| 项目实践回流 | 只读分析用户指定的一个 Product 文件，提出可复用知识候选，不修改项目文件 |
| 知识时效检查 | 找出可能需要重新验证的动态事实，不自动判定内容错误 |
| 体检、迁移与恢复 | 检查断链、状态和规则漂移，并为备份、迁移、恢复和有限修复提供安全预览 |

## 平台兼容性

面向 Codex 和 Claude Code 设计。Codex 已在 macOS 和 Windows 上完成测试；Claude Code、Linux 和 OpenClaw 本版本未做实测。

## 安装

把下面这句话发送给你的 Agent：

```text
帮我安装这个 Skill：
https://github.com/chemny/obsidian-wiki-manager
```

Agent 会根据当前客户端选择安装方式，检查 Python 环境，并验证 Skill 是否成功加载。

## 快速开始

对 Agent 说：

```text
使用 obsidian-wiki-manager 检查我的 Obsidian 知识库。只给我初始化预览，不要修改任何文件。
```

预期结果：得到一份只读报告，说明当前是空白库还是已有库、识别出的候选目录、准备新增的管理结构、可能的冲突以及写入前需要确认的内容。

## 使用示例

```text
使用 obsidian-wiki-manager 给我的知识库做一次完整体检。只生成报告，不要自动修复。
```

```text
更新我的知识库。先列出待判断队列，让我决定摄入哪些资料。
```

```text
查询我的知识库：Codex 和 Obsidian 如何形成自生长知识系统？请标出使用的真实 Wiki 页面。
```

```text
检查知识时效性。只生成待核验报告，不要修改 Wiki 正文。
```

## 工作原理

```mermaid
flowchart LR
    A["Inbox 与 Sources<br/>用户所有，AI 只读"] --> B["Agent 语义判断"]
    B --> C["AI Wiki<br/>来源、概念、专题"]
    C --> D["查询、写作和项目应用"]
    D --> E["实践回流与时效复核"]
    E --> C
    F["Wiki Manager<br/>规则、状态、报告"] --> B
    F --> C
```

所有 Python 脚本只使用标准库，负责安全文件边界和确定性校验。脚本不会替代 Agent 的语义判断，也不会作为后台服务自动运行。

## 安全边界

它不会：

- 在正常知识工作流中移动、重命名、覆盖或删除 Inbox 和 Sources 原始资料；
- 修改 `.obsidian/`、配置的排除目录、Products 或飞书正文；
- 自动摄入所有新文件；
- 把知识查询或体检变成写操作；
- 静默覆盖互相冲突的结论；
- 跳过预览和确认直接执行 Schema 迁移、恢复或修复。

## 仓库结构

```text
obsidian-wiki-manager/
├── SKILL.md
├── README.md
├── README.zh.md
├── LICENSE
├── agents/
│   └── openai.yaml
├── assets/
│   └── vault/
│       ├── 首页.md
│       ├── AGENTS.md
│       ├── CLAUDE.md
│       ├── 20-Wiki/index.md
│       ├── 30-Context/
│       └── 90-Wiki-Manager/
├── references/
├── scripts/
└── tests/
```

初始化器会把 `assets/vault/首页.md`、`assets/vault/AGENTS.md`、`assets/vault/CLAUDE.md`、`assets/vault/20-Wiki/index.md`、`assets/vault/30-Context/Profile.md`、`assets/vault/30-Context/Writing-Style.md`、`assets/vault/30-Context/Audience.md`、`assets/vault/30-Context/Preferences.md`、`assets/vault/90-Wiki-Manager/README.md`、`assets/vault/90-Wiki-Manager/config.yaml` 和 `assets/vault/90-Wiki-Manager/tag-taxonomy.json` 作为可移植的 Vault 初始文件。

## 运行要求

- Python 3.10 或更高版本
- Agent 已获得所选 Obsidian Vault 的读取权限
- 日常使用需要 Obsidian；文件检查时 Obsidian 不必保持打开
- 不需要安装第三方 Python 包
- 除非用户明确要求核验外部最新事实，否则不需要联网

## 许可证

MIT。版权归 `chemny` 所有。见 [LICENSE](./LICENSE)。

### 兼容性说明

Obsidian、Codex、OpenAI、Claude、Anthropic 等名称只用于说明兼容性。本项目与这些公司不存在隶属或官方背书关系。
