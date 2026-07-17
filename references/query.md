# 查询知识库（Query）

## 确定性工具顺序

1. 运行 `resolve_context.py --task query`；普通查询应返回空 Context。
2. 运行 `search_wiki.py`，先搜索 Topics、Concepts、Sources 与默认历史知识范围。
3. AI 根据结果读取必要页面；仅在证据不足时回读原始来源。
4. 回答完成后，用 `validate_citations.py` 校验准备引用或归档的 Markdown。
5. 查询默认到此结束，不写入 Vault。
6. 用户明确确认沉淀后，准备 Topic 草稿，先运行 `record_query.py` 预览，再使用 `--write` 归档。
7. 预览并重建 index。

## 查询顺序

1. 读取 `paths.wiki/index.md`。
2. 搜索相关 Topics 与 Concepts。
3. 阅读相关 Sources 摘要。
4. 只有在需要核验证据或 Wiki 信息不足时回读原始资料。
5. 只有任务涉及个人表达、受众、偏好或个人决策时，按 `context` 路由读取配置允许的文件。

## 分层查询路由

- 默认知识问题：`search_wiki.py VAULT QUERY --scope default`。
- 产品、项目或实践问题：使用 `--scope products`，在默认范围上增加 `search.product_roots`。
- 飞书、课程或训练营问题：使用 `--scope feishu`，在默认范围上增加 `search.feishu_roots`。
- 用户明确要求全库深度查询：使用 `--scope all`，并按受管 Wiki、历史知识、Products、飞书只读资料分组说明。

不要把 Products 或飞书加入默认查询。多词问题至少匹配两个有效查询词；“AI、与、如何”等泛词不能单独造成命中。

不要为了普通事实查询加载全部个人上下文。

## Context 路由

- 普通知识查询：`--task query`，不读取 Context。
- 写作表达：`--task writing`，只读取路由实际返回的文件。
- 个人判断：`--task personal`，只读取路由实际返回的文件。
- 知识库体检：`--task lint`，不读取 Context。

若 `config.yaml` 将 `context.mode` 设为 `runtime_brief`，写作与个人判断只读取配置的运行摘要，不再同时加载本地四份个人资料。

当 `context.route_mode` 为 `configured` 时，各任务只使用相应的 `*_files` 列表；空列表表示不加载 Context。任何任务都不得进入 `context.excluded_roots`。

## 回答要求

- 先直接回答问题，再展开分析。
- 为关键结论标注可追溯的 Wiki 页面或原始来源。
- 区分来源事实、Wiki 综合与当前推断。
- 明确指出证据不足、来源冲突或可能过时的内容。
- 不把知识库没有的信息伪装成已有知识。

## 写回规则

查询默认只读，不更新日志或状态。

只有用户确认“保存、沉淀、归档”后：

1. 使用 Topic 模板保存原始问题、结论、分析、引用和 `context_used`。
2. 用 `validate_citations.py` 拒绝空链接、断链与同名歧义链接。
3. 运行 `record_query.py` 预览目标路径；只有 `--write` 才创建页面并记录操作。
4. 已存在的同名 Topic 默认拒绝覆盖；先人工判断是重复、更新还是另建专题。
5. 预览并更新 index。

临时问答、重复答案和缺少证据的推测不建议归档。
