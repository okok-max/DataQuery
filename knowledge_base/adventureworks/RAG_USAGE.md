# 业务知识 RAG 使用说明

实现：独立业务小节切分 → BGE-M3 向量 + 字段/关键词 GIN 索引 → RRF 融合 → Agent 消息侧上下文增强。
不经过 Mem0 的自动记忆推理，不把知识文件中的 SQL 当作待执行命令。

## 当前资料与索引

- 输入 `rag_documents.jsonl`：17 个主题和 17 个完整 SQL 示例。
- 输出 `chunks.jsonl`：66 个独立片段，其中业务小节 49 个、完整 SQL 示例 17 个。
- 每个片段包含主题、业务域、数据库、别名、版本、审核状态和来源；标题切分不会截断 SQL 或表格。
- 最长片段约 2,014 字符；更长的完整小节会报错要求重新按含义整理，而非强行截断。
- 默认目标：现有 pgvector 连接的 `mem0.public.querymind_business_knowledge`，namespace 为 `adventureworks`。
- 模型、连接、密钥从现有 `EMBEDDING_*` / `PGVECTOR_*` 配置读取；默认 BGE-M3 为 1024 维。

## PowerShell 命令

在实际运行项目 `E:\QueryMind-main` 中执行：

```powershell
cd E:\QueryMind-main

# 只切分，不访问模型和数据库
.\.venv\Scripts\python.exe -X utf8 scripts/knowledge/my_knowledge.py chunk

# 切分、向量化并更新独立业务表
.\.venv\Scripts\python.exe -X utf8 scripts/knowledge/my_knowledge.py index

# 查询实际索引数量与维度
.\.venv\Scripts\python.exe -X utf8 scripts/knowledge/my_knowledge.py status

# 已有向量库升级：增加并回填关键词索引，不调用嵌入接口
.\.venv\Scripts\python.exe -X utf8 scripts/knowledge/my_knowledge.py migrate

# 模拟 admin 权限检索，返回来源和片段
.\.venv\Scripts\python.exe -X utf8 scripts/knowledge/my_knowledge.py search "订单销售额和应收总额有什么区别" --groups admin
.\.venv\Scripts\python.exe -X utf8 scripts/knowledge/my_knowledge.py search "SalesYTD 是实时销售额吗" --groups admin
```

更新原始资料后，先同步更新 `rag_documents.jsonl`，再运行 index。该命令不会从 Markdown 自动重建原始 JSONL。
CLI 的 --groups 是本地操作者检索检查参数；线上权限来自 Agent 已解析的 user.group_memberships。

## Agent 接入

`my_agent.py` 在 DefaultLlmContextEnhancer 后追加 BusinessKnowledgeContextEnhancer。
请求组装时，以本轮真实用户问题检索；Memory Advisory、业务参考和运行时提醒不会被误当成用户问题。
每轮按 request_id 缓存，缓存键包含用户、用户组、会话和问题；工具循环复用结果，新一轮重新检索。
返回模型前添加 Business Knowledge Advisory，带来源、版本、相似度和草案状态，完整上下文限制在 6,500 字符。
数据库/模型暂时不可用时，只跳过业务参考；不会让普通聊天整体失败。可在后端日志查找 Business knowledge context / retrieval unavailable。

## 配置与评测

普通聊天默认启用；临时关闭可设置 `BUSINESS_KNOWLEDGE_ENABLED=false`。
默认返回最多 4 个片段，同一主题最多 2 个片段，减少重复占用上下文。
余弦相似度最低 0.40 只用于向量候选；关键词命中不使用该阈值，避免合法字段命中被误删。
可用 BUSINESS_KNOWLEDGE_TOP_K、BUSINESS_KNOWLEDGE_MIN_SIMILARITY、BUSINESS_KNOWLEDGE_MAX_CONTEXT_CHARS 调整。
RRF 的排名常量默认为 60，可用 BUSINESS_KNOWLEDGE_RRF_K 调整（1～1000）。
模型和数据库配置可用 BUSINESS_KNOWLEDGE_EMBEDDING_*、BUSINESS_KNOWLEDGE_PG_* 单独覆盖，详见 config.py。
不要把连接密码和 API key 写入知识文件或检索日志。

评测默认保持原基线。要比较有/无 RAG，可在评测进程设置 `EVAL_BUSINESS_KNOWLEDGE_ENABLED=true`。
评测会将同一个增强器加入请求，仅用于 AdventureWorks/PostgreSQL 会话；本次不自动运行付费 LLM 评测。
普通 Agent 重启后加载新接线；已有后端进程不会因源文件修改自动启用新模块，除非它本来启用了代码热重载。

## 更新、权限与审核

- 片段 ID 由原文档 ID 与小节标题确定；内容、权限、来源或版本变化会更新摘要。
- 重跑索引跳过未变化片段，不再生成相同向量。
- 全部向量请求成功后，变更统一提交。原文档删除的小节标为 inactive，不删除原行；恢复资料可重新激活。
- 模型/服务/维度有变时不混用旧向量；改用新 namespace 或新表并重建索引。
- SQL 查询在最近邻排名前过滤 namespace、模型指纹、active 和用户组，缓存也按权限隔离。
- 当前资料 allowed_groups 均为 admin；user 组默认检索不到这些片段。
- review_status=draft 和 business_approved=false 保持不变。能运行的 SQL 不是业务负责人已批准的口径。

## 字段/关键词与 RRF 混合检索

- `search_terms text[]` 保存标题、业务别名、正文以及元数据 tables/fields/columns 等内容中的词项；`field_terms text[]` 保留 SQL 字段、表名候选，匹配时权重更高。两列分别使用 GIN 数组倒排索引。
- 英文字段不区分大小写，保留 SalesYTD、sales.salesperson、order_qty 等完整名称；普通关键词另外处理驼峰和下划线。
- 中文使用一致的 2～4 字字符片段匹配，不依赖英文分词器。这是轻量词面召回，不是中文语言学分词，也不是 BM25；复杂同义表达由 BGE 向量路补充。
- 两路各取最多 top_k × 4 个候选。关键词路先按字段匹配数加权和正文词项匹配排序；随后 RRF 按 `Σ 1/(k + rank)` 融合，重复片段只返回一次，分数相同按片段 ID 稳定排序。
- 两路 SQL 都在候选排名前过滤 namespace、模型指纹、active 和用户组；不会先全库选取结果再过滤权限。
- `similarity` 始终是实际余弦相似度；`rrf_score` 是排名融合分数，不是置信度。CLI 与上下文来源另外提供 retrieval_sources、vector_rank、keyword_rank 和 keyword_score。
- 从旧代码升级先执行 `migrate`，然后重启后端。迁移只增加字段/GIN 索引并回填词项，不改正文、ACL、向量或内容哈希；重复执行安全。以后 index 会同步更新词项。
- 只读搜索不会执行 DDL；尚未迁移的表应先升级。现有请求级内存缓存保持不变，未引入 Redis。

实现参考：[PostgreSQL GIN 数组索引](https://www.postgresql.org/docs/16/indexes-types.html#INDEXES-TYPES-GIN)、[RRF 排名融合](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)。

## 实现参考

- [SiliconFlow 嵌入接口](https://api-docs.siliconflow.cn/docs/api/embeddings-post)：BGE-M3 使用固定维度输出，本实现不发送不支持的 dimensions 参数。
- [pgvector 官方说明](https://github.com/pgvector/pgvector)：使用余弦距离进行精确近邻搜索；当前 66 条片段无需额外近似索引。

## 本次接入验证

66 个片段均已存入实际 pgvector，1024 维；重复索引全部复用，未再次嵌入。5 个检索样例命中对应资料；普通 user 组检索结果为 0 且不调用嵌入接口。实际 my_agent.build_agent() 的请求组装成功注入业务参考，两次迭代只嵌入一次问题，SQL 治理保留原始用户问题。

15 项 RAG 单元测试与 48 项原有治理、SQL 输出、记忆范围检查通过。检索样例仅是接入检查，不构成整体准确率评测；未调用 DeepSeek 生成答复。证据见 [RAG 验证记录](evidence/rag_verification.json)。后端已加载新模块并通过健康检查。

## 2026-10-17 混合检索升级验证

26 项业务 RAG/混合检索单元测试、63 项现有且不依赖 pytest 夹具的治理/输出/记忆检查通过；依赖夹具的测试未运行。
实际 PostgreSQL 的 66 条有效片段均完成关键词回填，原文、向量、权限、内容哈希和原更新时间保持不变，重复迁移通过。
临时表中验证了真实 INSERT/UPSERT、词项随内容更新、停用，以及两条检索 SQL 对无权限、inactive、其他 namespace/模型记录的过滤；测试事务最终回滚。
6 个检索样例均命中预期主题，包含 SalesYTD、缺失 linetotal、时薪、拒收比例、库存位置和订单金额口径。
同一请求两次增强仅检索一次，参考消息保留 RRF 排名与实际余弦相似度。未运行完整 SQL 问答准确率评测。
证据见 [混合检索验证](evidence/hybrid_verification.json)。
