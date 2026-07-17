# 来源状态契约

`90-Wiki-Manager/State/sources.jsonl` 每行保存一个来源的最新已提交状态。使用 UTF-8 JSON Lines，按路径排序；同一路径只能出现一次。

## 字段

| 字段 | 说明 |
|---|---|
| `schema_version` | 当前为 1 |
| `path` | Vault 内相对路径 |
| `hash` | 已处理内容的 SHA-256 |
| `size` | 提交时文件大小 |
| `mtime_ns` | 提交时修改时间 |
| `status` | `processed` 或 `failed` |
| `processed_at` | UTC ISO 8601 时间 |
| `source_summary` | 对应来源摘要路径 |
| `wiki_pages` | 本次验证过的 Wiki 页面 |
| `error` | 失败原因；成功时为 null |

## 扫描状态

`scan_changes.py` 将当前文件与已提交状态比较，输出：

- `new`：没有状态记录。
- `changed`：路径相同但内容哈希变化。
- `moved`：唯一的新路径与唯一缺失路径哈希相同。
- `missing`：已提交路径不再存在。
- `failed`：上次处理失败且内容未变化。
- `unchanged`：路径和已处理哈希一致。

内容相同的新文件超过一个时不要猜测移动关系，分别标为 new 与 missing。

## 提交规则

- 扫描只读，不直接改状态。
- AI 完成页面写入并验证后，才运行 `record_ingest.py`。
- 使用 `--expected-hash` 防止读取期间来源发生变化。
- processed 必须提供位于 Wiki Sources 下的来源摘要。
- 来源摘要的 `source_path` 与 `source_hash` 必须和当前来源一致。
- moved 提交必须提供 `--moved-from`，并验证旧状态哈希。
- failed 必须记录明确错误，后续扫描继续显示。
- 状态文件使用原子替换，禁止手工追加重复记录。

## Schema 与迁移状态

- `config.yaml` 的 `schema_version` 表示 Vault 运行结构版本，当前为 2。
- `version.json` 记录 Manager 版本、Schema 版本和规则哈希。
- `State/migrations.jsonl` 每行记录一次完成的 Schema 迁移，包括迁移时间、起止版本和备份路径。
- 来源处理状态仍只保存在 `sources.jsonl`；不要把迁移日志混入来源状态。

## 待处理队列

`90-Wiki-Manager/State/triage.jsonl` 保存尚未摄入资料的人工队列决定，同一路径只保留一条当前记录。

- 没有记录：`pending`，等待判断。
- `selected`：已选中，准备摄入。
- `deferred`：暂缓处理，不修改原文件。
- `excluded`：人工排除，不进入自动摄入。
- `processed` 不写入 triage；它只由 `sources.jsonl` 的已验证摄入状态产生。

使用 `triage_sources.py` 预览并写入决定，不要手工追加 JSONL。将状态恢复为 `pending` 时删除对应队列记录。队列记录保存决定时的来源哈希；如果文件内容变化，旧决定自动视为过期，资料重新进入 pending。
