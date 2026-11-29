# 使用 Ragas 评测业务知识 RAG

入口为 `scripts/evaluation/my_rag_evaluation.py`。采集与评分分开运行，不会给正常聊天增加评测调用。

## 环境

- `retrieve` / `collect`：使用现有 Agent 的 `.venv`，复用 BGE-M3、pgvector，以及 DeepSeek 配置。
- `score` / `doctor`：使用单独的 `.venv-ragas`，避免改变 Agent 环境。
- 当前适配 Ragas 0.4.3 的 `ragas.metrics.collections`。依赖文件限制 LangChain 版本，因为新版已移除 Ragas 0.4.3 导入的旧 provider 模块。

在运行项目目录中准备评分环境（本机 Python 3.12 位于 E:\Anaconda）：

```powershell
cd E:\QueryMind-main
uv venv --python E:\Anaconda\python.exe .venv-ragas
uv pip install --python .venv-ragas\Scripts\python.exe -r requirements-ragas.lock.txt
.\.venv-ragas\Scripts\python.exe -X utf8 scripts/evaluation/my_rag_evaluation.py doctor
```

已有环境不用重复创建。lock 文件记录本次验证的完整版本；requirements-ragas.txt 描述直接依赖与兼容范围。
doctor 只检查 API 导入和密钥是否配置，不调用模型。
所有命令默认读取当前项目 `.env`；也可在子命令前指定 `--env-file "其他路径"`。

## 1. 仅检查检索，不调用聊天模型

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/evaluation/my_rag_evaluation.py retrieve --output eval_output\rag_demo\retrieval\samples.jsonl
```

默认使用 `src/evals/datasets/rag_business_smoke.jsonl`：6 条业务问题和 1 条普通用户无权限检查。
这里只调用问题嵌入和知识检索；不生成回答、不修改知识库。
通过真实 BusinessKnowledgeContextEnhancer 收集最终放进上下文的片段，超出长度预算的候选不计入。

输出同目录下 `retrieval_report` 包含 Hit@K、MRR 和空结果契约检查。
示例中的文档编号是可接受命中的非穷尽集合，不据此声称完整 Recall@K。
标注完整片段或文档集合后，可设置 `relevance_labels_complete=true` 计算 ID 召回率。

## 2. 采集真实 Agent 回答

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/evaluation/my_rag_evaluation.py collect --provider deepseek --limit 1 --output eval_output\rag_demo\agent\samples.jsonl
```

去掉 `--limit 1` 可运行整份数据。`--dataset` 可指定自己的 JSONL，`--timeout` 控制每题最长时间，默认 600 秒。
这一步调用现有 EvaluationRuntime：每题隔离会话、NoOpAgentMemory，只注册 schema_retrieve 和只读 run_sql，不使用网站的文件/安装等工具。
SchemaMemory 复用已有内容，不做 schema 全量重建。该独立评测进程强制启用业务知识增强，不改实际 `.env`。

每题记录：

- `user_input`、人工 `reference`、用户组和相关知识编号。
- `retrieved_contexts`：最终模型请求中实际注入的 KB 片段，按最终顺序保存。
- `sources`：片段 ID、来源、版本、RRF 分数及检索路径。
- `response`：会话存储中的最终助手回答，不使用标准答案冒充生成结果。
- `tool_contexts`：最终模型请求中真实可见的工具结果文本，用于解释 SQL 数值证据。
- `context_trace`：各轮请求的知识和工具证据；并记录检索配置、生成模型与耗时。

记录的是评测 Agent 的实际请求，不是网站在线会话日志；同样的治理、增强和工具实现会复用。
现有会话、知识文档和 Mem0 不作为评测写入目标。查询工具本身仍可能生成正常的 SQL 结果文件。

## 3. 对采集文件执行 Ragas 评分

```powershell
.\.venv-ragas\Scripts\python.exe -X utf8 scripts/evaluation/my_rag_evaluation.py score --input eval_output\rag_demo\agent\samples.jsonl --output-dir eval_output\rag_demo\scores
```

默认指标：

| 指标 | 数据与意义 |
|---|---|
| context_precision | 实际 KB 片段与标准答案的相关性、排名质量 |
| context_recall | 标准答案中的信息能否在实际 KB 片段中找到 |
| faithfulness | 实际生成回答是否由 KB 片段和最终请求可见的工具结果支持 |
| answer_relevancy | 用评审模型反向生成问题，再用 BGE 判断与原问题的相关性 |

只评分检索可以使用：

```powershell
.\.venv-ragas\Scripts\python.exe -X utf8 scripts/evaluation/my_rag_evaluation.py score --input eval_output\rag_demo\retrieval\samples.jsonl --metrics context_precision context_recall --output-dir eval_output\rag_demo\retrieval_scores
```

`--metrics retrieval` 只输出本地编号/空结果检查，不调用评审模型。
`--max-concurrency` 默认 1，范围 1～8；`--timeout` 默认每项指标 180 秒。少量样例验证后再扩大题量。
输出目录必须是新目录或空目录；采集文件也不覆盖已有文件，避免意外丢失对比记录。

评分环境变量（均从 `.env` 读取，不在代码中填写密钥）：

```dotenv
# 留空时复用 DEEPSEEK_API_KEY / DEEPSEEK_BASE_URL / DEEPSEEK_LLM_MODEL
RAGAS_JUDGE_API_KEY=
RAGAS_JUDGE_BASE_URL=
RAGAS_JUDGE_MODEL=
```

answer_relevancy 复用 BUSINESS_KNOWLEDGE_EMBEDDING_* / EMBEDDING_* 中的 BGE 模型和密钥，DeepSeek 不负责生成嵌入。
评审与生成可使用不同模型；同一个模型自评的结果需要人工抽查。
代码设置 `RAGAS_DO_NOT_TRACK=true`，不依赖托管评测平台；配置的评审与嵌入服务仍会接收评分所需的文本。

## 输出与解释

- `scores.jsonl`：逐题分数、跳过原因、异常类型。
- `scores.csv`：便于表格检查。
- `summary.json`、`report.md`：均值和每项成功评分数量，记录 Ragas 版本、评审模型与输入摘要。
- 每题完成即保存检查点；中途中断后可单独对已完成的采集文件评分。

缺少回答时，不会计算忠实度或回答相关性；缺少标准答案时，跳过依赖标准答案的指标。
无上下文的正常正例召回率记为 0；预期无权限空结果使用规则检查，不伪造一个完美的 LLM 分数。
调用失败和非有限分数记为 null，保留异常类型并统计缺失数量，不能只看排除失败后的均值。

默认 7 条仍是接入冒烟样例。另提供 30 条待人工审核题，详见[逐题审核清单](rag-business-dataset-review.md)：

- `src/evals/datasets/rag_business_dev.jsonl`：20 条开发题，用于调整切分、检索和提示词。
- `src/evals/datasets/rag_business_validation.jsonl`：10 条保留验证题，固定配置后再运行。
- 每题包含简短问题、参考答案、来源版本、必须覆盖的事实及不得编造的结论；全部标记 `pending_human_review`，不能称为人工金标准。
- 共 24 条可回答题、4 条资料不足需澄清题、2 条权限题。权限题与管理员对照题同问不同组；空结果只验证知识注入，不证明整个系统的权限隔离。
- 两组共享业务主题，且部分主题已用于冒烟测试；这不是完全未见过的盲测集。资料不足题不要求检索为空，澄清是否正确需人工检查。

例如，先审核开发集，再只跑检索：

```powershell
.\.venv\Scripts\python.exe -X utf8 scripts/evaluation/my_rag_evaluation.py retrieve --dataset src\evals\datasets\rag_business_dev.jsonl --output eval_output\rag_dev_v1\retrieval\samples.jsonl
```

需要生成回答时，将 `retrieve` 改为 `collect --provider deepseek`，并换用新的输出路径，再按上文 `score` 命令评分。最终验证时换用 validation 数据集和独立输出目录。运行器允许未审核草稿用于调试，不会自动把它们升级为正式评测题；评分前应确认审核状态并保留原始样本。

Ragas 分数不代替现有 SQL 结果正确性、治理误拒率、RLS/会话隔离与性能测试。

参考：[官方仓库](https://github.com/vibrantlabsai/ragas)、[Context Precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/)、[Faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/)。
