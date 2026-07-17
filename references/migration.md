# 版本、迁移与恢复

## 基本原则

- 先运行 `check_upgrade.py`，只读确认当前 Schema、版本和本地规则漂移。
- 迁移默认只预览；使用 `--write` 前必须生成可校验备份。
- 不通过迁移移动、重命名或删除 Inbox、Sources 与用户 Wiki 页面。
- 不覆盖本地修改过的规则；规则漂移只报告，由用户决定保留还是升级。
- 恢复默认只预览，只恢复备份清单中的文件，不删除 Vault 中额外存在的文件。

## 升级顺序

```bash
python3 scripts/check_upgrade.py "/path/to/Vault" --json
python3 scripts/migrate_vault.py "/path/to/Vault" --backup "/path/to/backup.zip" --json
python3 scripts/migrate_vault.py "/path/to/Vault" --backup "/path/to/backup.zip" --write --json
python3 scripts/validate_structure.py "/path/to/Vault"
python3 scripts/lint_wiki.py "/path/to/Vault" --json
```

迁移完成后保留 `90-Wiki-Manager/State/migrations.jsonl`，每行记录一次 Schema 转换和备份位置。

## 备份范围

- `managed`：AGENTS、CLAUDE、Wiki 索引和整个 `90-Wiki-Manager/`。用于迁移与系统修复。
- `full`：除 `.obsidian/`、符号链接和备份文件本身以外的整个 Vault。只有用户明确要求完整备份时使用。

ZIP 中必须包含 `OWM-BACKUP-MANIFEST.json`，列出相对路径、SHA-256 和文件大小。恢复前先校验所有条目。

## 安全修复

`repair_vault.py` 只允许：

- 创建缺失但可由当前 Skill 确定生成的系统文件。
- 创建缺失的受控 Wiki 索引。
- 重建已有索引中的 OWM 受控区。

不要自动修复断链、同名冲突、概念合并、过时结论、来源缺失或用户自定义规则。
