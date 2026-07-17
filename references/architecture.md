# 架构与目录

## 目标

将常见的“来源—知识—应用”LLM Wiki 思路落地为适合 Obsidian 的五个功能区，并同时支持空白 Vault 与已有 Vault。

## 默认空白 Vault

```text
Vault/
├── 首页.md
├── 00-Inbox/
│   └── Clippings/
├── 10-Sources/
├── 20-Wiki/
│   ├── Sources/
│   ├── Concepts/
│   ├── Topics/
│   └── index.md
├── 30-Context/
│   ├── Profile.md
│   ├── Writing-Style.md
│   ├── Audience.md
│   └── Preferences.md
├── 90-Wiki-Manager/
│   ├── README.md
│   ├── config.yaml
│   ├── version.json
│   ├── Rules/
│   ├── State/
│   └── Templates/
├── AGENTS.md
└── CLAUDE.md
```

不要创建隐藏的 `.ai-wiki/`。创建根目录 `首页.md` 作为普通用户总入口；使用 `20-Wiki/index.md` 作为机器可重建的知识索引，使用 `90-Wiki-Manager/README.md` 作为详细使用说明。三者职责不得混用。

## 三层导航

1. `首页.md`：只回答“我要做什么”和“应该进入哪个功能区”，不展开具体文件。
2. 一级目录导航：只列二级入口和少量必要规则，不手工维护长文件清单。
3. 二级导航或 `20-Wiki/index.md`：列出具体专题和知识页面；受控索引由脚本重建。

已有 Vault 的一级目录保持原样。接入时可以根据真实路径创建或改造首页与导航，但不得为了套用默认命名移动目录。

## 功能区

### 00-Inbox

接收未经筛选的高频输入。将 Obsidian Web Clipper 默认输出放到 `00-Inbox/Clippings/`。处理完成后不要自动移动文件；由状态记录判断是否处理过。

### 10-Sources

保存用户确认长期保留的原始资料。不要预建文章、日记、人物等领域分类；允许用户自行建立主题目录。

### 20-Wiki

- `Sources/`：一份原始资料对应一份可追溯摘要。
- `Concepts/`：跨来源持续更新的概念、人物、工具和方法。
- `Topics/`：查询沉淀、比较和跨概念专题。
- `index.md`：给用户和 AI 使用的内容索引。

使用 frontmatter 区分页面类型，不再为每种概念建立目录。

### 30-Context

保存 AI 需要按任务调用的个人上下文。普通用户可将这里作为唯一来源；已有外部 Creator Profile 的用户只放编译后的运行摘要或来源指针，避免重复维护。

### 90-Wiki-Manager

保存 Vault 专属配置、运行规则、状态、日志和模板。保持可见，以便 Obsidian 搜索、版本管理和人工检查。

- `version.json`：记录 Manager、Schema 和已安装规则哈希。
- `State/migrations.jsonl`：记录已执行的 Schema 迁移及其备份位置。
- 不把 ZIP 备份长期放在 Vault 内；默认保存到 Vault 同级备份目录或用户指定位置。

## 已有 Vault 接入

1. 扫描现有顶层目录和关键文件。
2. 识别 Inbox、Clippings、长期资料、现有 Wiki 与个人上下文。
3. 生成路径映射草案。
4. 展示准备新增和复用的路径。
5. 不移动、重命名或覆盖已有文件。
6. 用户确认后才写入 Vault 专属配置。

已有 Vault 不必改成默认目录；`90-Wiki-Manager/config.yaml` 是路径真相来源。

默认结构只用于新建 Vault，不是对已有 Vault 的改造要求。已有 Vault 的一级目录、Products、历史 Wiki 和用户明确保护的目录保持原样；只有 `paths.wiki` 获得 AI Wiki 写权限，`search.additional_roots` 始终只读，`search.excluded_roots` 完全排除。

## 双平台入口

`AGENTS.md` 和 `CLAUDE.md` 只完成三件事：

1. 指向 `90-Wiki-Manager/config.yaml`。
2. 指向 `90-Wiki-Manager/Rules/`。
3. 重申 Raw Sources 只读及重要写入确认。

不要在两个入口文件中维护完整工作流。
