# DataQuery

DataQuery 是一个面向业务数据库的自然语言查询（Text-to-SQL）框架。用户可以在聊天界面用自然语言提出数据问题，Agent 会检索相关的表、字段和关联关系，据此生成 SQL，并在执行前检查查询权限和安全规则。查询结果可在界面中以表格、文字摘要或图表呈现。

## 功能与边界

| **模块** | **当前支持** |
| ------ | -------- |
| 自然语言查数 | Agent 根据问题生成并执行 SQL，可结合工具返回的错误和结果修正查询。 |
| 意图解析与澄清 | 识别查数和解释类请求，在缺少关键业务条件时追问，收到补充后继续原任务。 |
| Schema 检索 | 检索表、字段和外键关系，支持混合、向量、图和关系扩展四种模式。 |
| Schema 管理 | 支持初始化表结构、查看表和字段、检查描述完整度，以及用 AI 补充业务描述。 |
| 业务知识 RAG | 混合检索指标口径、字段释义和 SQL 示例，将带来源和版本的片段提供给 Agent。 |
| 会话与 Agent 记忆 | 保留多轮对话，可保存和搜索成功的工具用法，也支持保存文本记忆。 |
| 会话内主题隔离 | 同一会话可用「换个话题」开启新主题，也可用「切回 #1」继续之前的主题。各主题分别保留对话历史、工具结果和待澄清事项。 |
| 上下文压缩 | 模型输入达到设定阈值时，尝试将早期对话压缩为摘要，优先保留查询条件、已执行的 SQL 和结果文件引用，并保留本轮消息及工具调用结果。 |
| SQL 治理与权限 | 支持按用户组控制工具访问，执行前检查 SQL，并按销售地区规则过滤受保护表。 |
| 审计与监控 | PostgreSQL 记录工具执行审计事件，Prometheus 可通过 `/metrics` 抓取运行指标。 |
| 离线评测 | 支持 SQL 正确性、预期行为检查，以及用 Ragas 评测业务知识检索和回答质量。 |

## 目录与架构

### 主要目录

```text
.
├── dataquery.py              # 命令行启动入口，支持后端、前端或同时启动
├── my_agent.py               # 组装 Agent、注册工具并启动 FastAPI 后端
├── webcomponent_demo.py      # 提供演示页面和静态资源
├── pyproject.toml            # Python 项目信息、依赖和命令入口
├── .env.example              # 环境变量配置模板
├── src/
│   ├── DataQuery/           # 后端 SDK 与运行时
│   │   ├── core/            # Agent 循环、主题路由、工作流、治理和上下文管理
│   │   ├── server/          # FastAPI 路由与聊天请求处理
│   │   ├── tools/           # Schema 检索、SQL 执行和可视化工具
│   │   ├── capabilities/    # SQL 执行、记忆和文件存储等接口
│   │   ├── components/      # 后端返回的结构化界面组件模型
│   │   ├── integrations/    # 模型、数据库、记忆和业务知识库的具体实现
│   │   └── rls_config.yaml  # 行级访问规则与 SQL 检查配置
│   └── evals/               # 评测数据集、RAG 评分和报告生成
├── frontends/
│   └── webcomponent/        # 聊天界面、查询结果组件和 Schema 管理页面
├── knowledge_base/
│   └── adventureworks/      # 业务口径、SQL 示例和知识索引输入
├── scripts/
│   ├── evaluation/          # SQL 与业务知识 RAG 评测入口
│   ├── intent/              # 意图模型训练、部署和评测脚本
│   └── knowledge/           # 业务知识切分、建索引和检索检查脚本
├── tests/                    # 后端测试
└── docs/                     # 中英文组件说明与部署文档
```

### 运行架构

演示版由 `my_agent.py` 组装后端。浏览器从 `webcomponent_demo.py` 加载演示页面和静态资源，聊天组件直接连接 FastAPI。Agent 调用模型和工具，FastAPI 将处理进度和结果返回给前端。

```mermaid
flowchart TD
    UI["浏览器 · DataQuery Web Component"] <-->|"SSE / WebSocket / 轮询"| API["FastAPI · 聊天与 Schema API"]
    API <--> Agent["Agent · 工作流、上下文与工具调度"]
    Agent <-->|"模型请求与响应"| LLM["OpenAI 兼容模型服务"]
    Agent <--> Tools["工具注册与治理 · Schema 检索 / SQL / 图表"]
    Agent <-->|"会话历史"| Files["本地会话文件"]
    Agent --> Retrieval["Agent Memory / 业务知识 RAG"]
    Tools -->|"执行 SQL"| PG["PostgreSQL · 业务数据库"]
    Tools -->|"检索 Schema"| Schema["Schema Memory"]
    Tools -->|"写入审计"| Audit["PostgreSQL · 审计日志"]
    Schema --> Graph["Neo4j · 表、字段与外键关系"]
    Schema --> Vector["pgvector · 向量索引"]
    Retrieval --> Vector
```

## Agent 执行流程

```mermaid
flowchart TD
    Start(["收到用户消息"]) --> Session["解析用户，加载或创建会话"]
    Session --> Topic["处理主题切换，定位当前主题"]
    Topic --> Workflow{"本轮能否由主题导航或内置命令直接处理？"}
    Workflow -->|"能"| Shortcut["返回导航提示或命令结果"]
    Workflow -->|"不能"| Intent["解析意图，判断是否续接待澄清任务"]
    Intent --> Clarify{"是否需要补充关键条件？"}
    Clarify -->|"需要"| Question["保存待澄清任务，返回追问"]
    Clarify -->|"无需"| Context["组装当前主题历史、记忆和业务知识"]
    Context --> Model["检查输入预算，按需压缩历史并请求模型"]
    Model --> Decision{"模型是否请求调用工具？"}
    Decision -->|"否"| Answer["返回最终回答"]
    Decision -->|"是"| Tools["检查工具权限和参数，按规则校验并执行"]
    Tools --> Feedback["将结果、错误或拒绝原因写回当前主题"]
    Feedback --> Limit{"是否达到工具循环上限？"}
    Limit -->|"否"| Context
    Limit -->|"是"| Warning["停止循环并提示任务可能未完成"]
    Shortcut --> End(["保存会话，结束本轮"])
    Question --> End
    Answer --> End
    Warning --> End
```

查数时，模型可以先用 `schema_retrieve` 确认表、字段和关联关系，再用 `run_sql` 执行查询。Agent 会把工具结果和运行进度推送给前端，并把反馈交给模型，用于修正查询或生成回答。高置信度的解释类请求可以检索 Schema 和业务知识，SQL 执行会被拦截。[Agent 循环说明](docs/zh/components/agent-loop.md) · [意图解析与澄清续接](docs/zh/intent-clarification.md)

## 环境与端口

本地演示需要 Python 3.10 或更高版本、`uv`、Node.js 和 npm。前端锁定的 Vite 要求 Node.js 20.19+（20.x）或 22.12+。数据服务需要 PostgreSQL、pgvector 和 Neo4j，模型服务的地址和密钥在 `.env` 中配置。手工导入 AdventureWorks 示例数据时还需要 `psql` 和 Ruby。

| 服务 | 本地默认地址或端口 | 用途 |
| --- | --- | --- |
| FastAPI 后端 | `http://127.0.0.1:8000` | 聊天与 Schema API，健康检查路径为 `/health` |
| 演示前端 | `http://127.0.0.1:8080` | 打开 DataQuery 聊天页面 |
| PostgreSQL / pgvector | `localhost:5432` | 业务库 `adventureworks`、向量库 `mem0` 和审计库 `postgres` |
| Neo4j | `bolt://localhost:7687` | Schema Memory 的表、字段和外键关系 |

后端源码默认绑定 `0.0.0.0`。演示入口将请求解析为管理员身份，下文的本地启动命令显式绑定到 `127.0.0.1`。

## 首次启动

1. 在仓库根目录安装依赖、构建前端，并准备本地配置文件。

   ```powershell
   uv sync
   npm.cmd --prefix .\frontends\webcomponent ci
   npm.cmd --prefix .\frontends\webcomponent run build
   if (-not (Test-Path -LiteralPath '.env')) {
       Copy-Item -LiteralPath '.env.example' -Destination '.env'
   }
   ```

2. 按下方的[数据初始化](#数据初始化)准备 PostgreSQL 和 Neo4j，并根据[配置说明](#配置说明)填写 `.env` 中的数据库连接和模型凭据。
3. 启动演示。启动器先等待后端 `/health` 返回成功，再启动前端并打开浏览器。

   ```powershell
   uv run dataquery demo --agent-host 127.0.0.1
   ```

4. 在聊天页面发送 `/init_schema`，同步完成后可用 `/schema_list` 检查。再试问「AdventureWorks 有多少笔销售订单？」并查看返回结果。也可在另一个 PowerShell 窗口检查 API 是否启动。

   ```powershell
   Invoke-RestMethod 'http://127.0.0.1:8000/health'
   ```

## 日常启动、停止与更新

在仓库根目录运行。下面的后端和前端命令放在各自的 PowerShell 窗口，也可继续使用首次启动中的 `demo` 命令一起启动。

```powershell
# 只启动后端
uv run dataquery agent-only --host 127.0.0.1 --port 8000

# 只启动演示前端，连接已运行的后端
uv run dataquery web-only --port 8080 --api-base http://127.0.0.1:8000
```

停止时，在启动服务的终端按 `Ctrl+C`。如果前后端分开启动，分别停止两个终端里的进程。修改 `.env` 或后端代码后重启服务。使用演示前端时，修改前端源码后重新构建并刷新浏览器。端口冲突时，`demo` 模式可用 `--agent-port` 和 `--web-port` 指定端口，分开启动时用各自的 `--port`，同时更新前端的 `--api-base`。

同步远端代码前先用 `git status --short` 检查本地修改。确认工作区适合更新后，执行以下命令并重新启动。

```powershell
git pull --ff-only
uv sync
npm.cmd --prefix .\frontends\webcomponent ci
npm.cmd --prefix .\frontends\webcomponent run build
```

## 配置说明

后端和知识库脚本读取仓库根目录的 `.env`。表中列出了演示运行和常用功能的配置。[配置模板](.env.example)

| 配置项 | 作用 |
| --- | --- |
| `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL` | 配置主聊天和 Schema 补全使用的模型服务。演示入口传入的模型名为 `deepseek-v4-flash`。连接 DeepSeek 官方服务时，地址填 `https://api.deepseek.com`。[DeepSeek API 文档](https://api-docs.deepseek.com/) |
| `DATAQUERY_POSTGRES_*`、`DATAQUERY_AUDIT_POSTGRES_DATABASE` | 设置业务库连接与审计库名。审计库默认是 `postgres`，使用与业务库相同的主机、端口和账号。 |
| `NEO4J_URI`、`NEO4J_USERNAME`、`NEO4J_PASSWORD`、`NEO4J_DATABASE` | 配置 Schema Memory 的图数据库。 |
| `MEM0_*`、`MEM0_PGVECTOR_*`、`OPENAI_API_KEY` | 配置 Agent Memory 的模型、嵌入和向量存储。模板默认使用 OpenAI 模型与嵌入。 |
| `EMBEDDING_*`、`LLM_*`、`PGVECTOR_*` | 配置 Schema Memory 的向量层。使用自定义嵌入服务时，填写服务地址、密钥和实际向量维度。 |
| `BUSINESS_KNOWLEDGE_*` | 配置业务知识 RAG 开关、检索参数和索引。可用 `BUSINESS_KNOWLEDGE_EMBEDDING_*` 单独配置其嵌入服务。 |
| `INTENT_ANALYSIS_ENABLED`、`INTENT_ANALYSIS_MODE`、`INTENT_LLM_*` | 意图解析默认启用，支持 `always` 和 `on_demand`。接入独立意图模型时同时填写 `INTENT_LLM_MODEL` 和 `INTENT_LLM_BASE_URL`。 |
| `DATAQUERY_CONTEXT_WINDOW_TOKENS`、`DATAQUERY_RESERVED_OUTPUT_TOKENS`、`DATAQUERY_CONTEXT_BUDGET_TRIGGER_RATIO` | 配置模型上下文窗口、预留输出量和压缩触发比例。默认比例为 `0.9`。 |
| `MAX_TOOL_ITERATIONS`、`SCHEMA_GOVERNANCE_*`、`SQL_GOVERNANCE_*` | 配置工具循环上限、Schema 检索停止条件和 SQL 校验规则。地区访问策略见 [`rls_config.yaml`](src/DataQuery/rls_config.yaml)。 |
| `DATAQUERY_CONVERSATIONS_DIR`、`DATAQUERY_QUERY_RESULTS_DIR` | 设置运行时文件目录，默认使用仓库根目录下的 `conversations/` 和 `query_results/`。 |
| `EVAL_*`、`RAGAS_JUDGE_*` | 配置离线评测的数据集、连接、评审模型和输出目录。[SQL 评测](docs/zh/evaluation.md) · [Ragas 评测](docs/zh/ragas-evaluation.md) |

统一启动器的监听地址和端口由命令行参数或当前进程的 `DATAQUERY_AGENT_HOST`、`DATAQUERY_AGENT_PORT`、`DATAQUERY_WEB_HOST`、`DATAQUERY_WEB_PORT` 决定。单独启动前端时，可通过 `--api-base` 或进程环境变量 `DATAQUERY_API_BASE` 指定后端地址。

## 数据初始化

### 准备业务库、向量库和 Neo4j

安装并启动 PostgreSQL 和 Neo4j，再安装与 PostgreSQL 主版本匹配的 pgvector。下面以本地服务和 `postgres` 初始化账号为例。若 `mem0` 已存在，直接启用 `vector` 扩展。将 Neo4j 的 Bolt 地址和登录信息写入 `.env`。[PostgreSQL Windows 安装包](https://www.postgresql.org/download/windows/) · [pgvector 安装说明](https://github.com/pgvector/pgvector) · [Neo4j 安装说明](https://neo4j.com/docs/operations-manual/current/installation/)

```powershell
createdb -h 127.0.0.1 -U postgres mem0
psql -h 127.0.0.1 -U postgres -d mem0 -c 'CREATE EXTENSION IF NOT EXISTS vector;'
```

如需从零导入 AdventureWorks，下载 PostgreSQL 转换脚本和微软的 OLTP 数据压缩包。将解压出的 CSV 放到 `update_csvs.rb` 和 `install.sql` 所在目录，在该目录运行以下命令。若已有导入好的业务库，设置 `DATAQUERY_POSTGRES_DATABASE` 指向其实际库名即可。[AdventureWorks PostgreSQL 转换工具](https://github.com/lorint/AdventureWorks-for-Postgres) · [微软 OLTP 数据压缩包](https://github.com/Microsoft/sql-server-samples/releases/download/adventureworks/AdventureWorks-oltp-install-script.zip)

```powershell
ruby update_csvs.rb
createdb -h 127.0.0.1 -U postgres adventureworks
psql -h 127.0.0.1 -U postgres -d adventureworks -v ON_ERROR_STOP=1 -f install.sql
psql -h 127.0.0.1 -U postgres -d adventureworks -c '\dt sales.*'
```

示例后端从 `person`、`humanresources`、`production`、`purchasing`、`sales` 五个 Schema 提取元数据。运行账号需要能读取这些 Schema 下的表，并能在配置的审计库中创建和写入 `public.audit_events`。如果向量存储使用其他数据库，也要在对应数据库启用 `vector` 扩展。

### 同步 Schema Memory

启动后在聊天框发送 `/init_schema`，将 PostgreSQL 的表、字段和关系同步到 Neo4j 和向量存储。普通同步会跳过已存在的表，可继续未完成的初始化。用 `/schema_list` 查看同步结果。`/init_schema force` 会先清空已有 Schema Memory 再重建，包括已补充的 Schema 描述，适用于需要完整重建的情况。

### 建立业务知识索引（可选）

配置知识库使用的 PostgreSQL 和嵌入服务后，在仓库根目录运行以下命令。`index` 默认读取 `knowledge_base/adventureworks/rag_documents.jsonl` 并写入向量和关键词索引，`status` 可检查索引状态。更新知识资料后可重新执行 `index`。可通过 `BUSINESS_KNOWLEDGE_ENABLED=false` 关闭聊天时的业务知识检索。[业务知识 RAG 使用说明](knowledge_base/adventureworks/RAG_USAGE.md)

```powershell
uv run python scripts/knowledge/my_knowledge.py index
uv run python scripts/knowledge/my_knowledge.py status
```
