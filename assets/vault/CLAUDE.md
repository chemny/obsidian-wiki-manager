# Obsidian Wiki Manager

面向用户的总导航是 `首页.md`。用户说“更新知识库”时，按 `90-Wiki-Manager/Rules/update.md` 执行统一更新流程。

读取 `90-Wiki-Manager/config.yaml` 和当前任务对应的 `90-Wiki-Manager/Rules/` 文件。

- `00-Inbox/` 与 `10-Sources/` 只读。
- `20-Wiki/` 由 AI 维护。
- `30-Context/` 按任务读取，修改前确认。
- `90-Wiki-Manager/` 的规则、结构和版本变更前确认。
- 初始化、批量写入、合并、重命名、删除和修复前先展示预览。
