# 意图解析与澄清续接

普通聊天消息先经过命令工作流，再进行一次意图解析。解析结果放入本轮 `ToolContext.metadata` 和 LLM 请求 metadata，键为 `intent_analysis`；补全后的任务文本键为 `resolved_user_message`。

任务要素会作为一条参考消息交给回答模型，不能覆盖用户原话。模型推断出的 SQL 特征只作为提示，不能自动成为强制的 NULL、CASE 或窗口语法要求；SQL 治理仍依据原始任务和现有校验规则判断。

## 运行流程

1. `/init_schema`、`/schema_list` 等已被工作流处理的命令直接返回，不调用解析模型。
2. 解析当前消息和最近的用户/助手对话，提取请求类型、业务对象、指标、维度、筛选条件、输出字段及 SQL 特征。
3. 只有高置信度且确实缺少关键用户选择时，才输出澄清问题。未知表结构应通过 schema 检索确认，不能一律要求用户提供；未指定日期也不自动视为条件不足。
4. 澄清问题沿用现有 SSE/WebSocket 的文字组件；随后发出 idle 状态和启用输入框组件，结束本轮，不调用业务工具。
5. 用户与助手消息都保存到会话。待澄清任务写在助手消息 metadata 中，不依赖进程内缓存或不被文件存储保存的会话额外字段。
6. 下一次使用相同 `conversation_id` 补充信息时，解析器判断是否继续原任务；继续则合并原任务和补充内容，再做完整性检查。仍不足可以继续追问；用户换话题时丢弃旧任务条件。

例如：

```text
用户：返回两个查询共有的不同值。
助手：请提供需要比较的两个查询，或说明两侧的数据范围和要比较的字段。
用户：左边是所有产品，右边是销售明细中的产品，比较 productid。
助手：结合原问题与补充条件，继续进行表结构检索和查询。
```

## 解释类请求

对于高置信度的指标解释或 SQL 解释，本轮只保留用户本来有权使用的 `schema_retrieve` 工具，知识 RAG 仍照常运行。SQL 治理不再注入“立即执行 SQL”的提示；执行注册器也会阻止意外的 `run_sql` 调用。这里的路由不会授予任何额外工具或数据权限。

## 开关与调用成本

`my_agent.py` 和 `EvaluationRuntime.create_session()` 都通过 `build_intent_analyzer()` 接入。同一轮工具循环复用解析结果，不重复调用解析器。直接自行构造 `Agent` 时，可通过 `intent_analyzer=IntentAnalyzer(llm_service)` 启用。

默认启用。需要对比旧行为时，在项目 `.env` 中设置：

```dotenv
INTENT_ANALYSIS_ENABLED=false
```

普通消息最多增加一次解析模型请求。明显缺少左右查询的裸集合运算问题由规则直接澄清。解析调用等待上限为 15 秒，失败或输出不合法时回退到普通 Agent 流程。后端在重启时读取配置，独立评测进程在下一次运行时读取。

本地意图模型延迟较高时，可以在 `.env` 设置 `INTENT_ANALYSIS_MODE=on_demand`。简单问候、明确列出全部对象、明确的标识符释义和 SQL 解释可直接用规则分类。存在待补任务、请求同时包含解释和执行，或规则无法判定时，继续交给意图模型。默认模式为 `always`。

### 接入独立的 SFT 小模型

在 `.env` 中填写已部署的模型名称和 OpenAI 兼容服务地址。服务需要支持 Chat Completions 的 JSON Schema 输出。

```dotenv
INTENT_LLM_MODEL=dataquery-intent-sft
INTENT_LLM_BASE_URL=http://127.0.0.1:8001/v1
INTENT_LLM_API_KEY=
```

本地服务允许匿名访问时，API key 可以留空。模型名称和地址均留空时，解析器使用原有聊天模型。独立模型只接收意图解析请求。业务知识和 Schema 仍在解析后按完整问题检索，主 Agent 继续生成和执行 SQL。

解析器只输出结构化提示，不读取评测参考答案，也不会执行其中的 SQL。它仍可能分类错误或过度澄清，应通过实际问题持续检查。

### 转换和校验 SFT 数据

为训练样本准备独立的 JSONL。每行保留 `id`、`user_input`、`history`，并新增人工标注的 `intent_analysis`。`expected` 可选，提供时会校验意图、路由、澄清和续接标签是否与运行时规则一致。用户任务的业务条件可以填写在 `metrics`、`dimensions`、`filters` 等字段中。

```json
{"id":"train_001","user_input":"统计 2024 年各供应商的采购订单数。","history":[],"intent_analysis":{"intent":"query_data","confidence":0.95,"metrics":["采购订单数"],"dimensions":["供应商"],"filters":["2024 年"],"missing_information":[],"clarification_question":"","continues_pending":false}}
```

续接样本应在历史助手消息中保存 `metadata.message_type=clarification` 和 `metadata.resolved_user_message`。转换程序按线上规则恢复 `pending_task`，再导出带 `prompt` 和 `completion` 的对话格式。`intent_pilot.jsonl` 留作评测。

```powershell
python scripts/intent/my_intent_sft.py src/evals/datasets/intent_train_raw.jsonl
python scripts/intent/my_intent_sft.py src/evals/datasets/intent_train_raw.jsonl --output src/evals/datasets/intent_train_sft.jsonl
```

第一条命令只校验。第二条在全部记录通过后创建新文件。校验失败时会报告行号。

### 在远程 GPU 上训练和部署

以下流程以 Linux、单张支持 CUDA 的 NVIDIA GPU 和 `Qwen/Qwen2.5-1.5B-Instruct` 为例。训练和推理分开使用 Python 环境。服务器的 GPU 驱动和 PyTorch 应支持同一 CUDA 环境。先用未微调模型和当前 DeepSeek 跑同一份 pilot 作为基线，再决定微调。参考 [Qwen 模型卡](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct)、[PyTorch 安装说明](https://pytorch.org/get-started/locally/) 和 [vLLM GPU 安装说明](https://docs.vllm.ai/en/stable/getting_started/installation/gpu/)。

把仓库里的 `scripts/intent/my_intent_train.py` 和已转换的 `intent_train_sft.jsonl` 复制到服务器的同一目录，再从该目录执行下面的命令。可选的 `--eval` 读取独立的、同格式的开发集。30 条 pilot 仍用于后续意图行为评测。使用服务器的 CUDA PyTorch 环境，安装训练依赖后先试跑几步。

```bash
python3 -m venv --system-site-packages .venv-intent-train
source .venv-intent-train/bin/activate
python -m pip install 'trl[peft]==0.24.0' 'transformers>=4.56.1,<5' 'peft>=0.17,<0.19'
python -c 'import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name())'
python my_intent_train.py --train intent_train_sft.jsonl --output intent-smoke --max-steps 2
python my_intent_train.py --train intent_train_sft.jsonl --output intent-adapter
```

如果有独立开发集，把 `--eval intent_dev_sft.jsonl` 加给正式训练命令。默认训练长度上限为 4096 token。脚本会报告超长样本，便于调整数据或 `--max-length`。单卡上训练前先释放基线推理占用的显存。训练得到的 LoRA 权重和配置会保存到 `intent-adapter`。[TRL 训练文档](https://huggingface.co/docs/trl/v0.24.0/en/sft_trainer)

**部署。** 在独立的推理环境中安装 vLLM。先用基础模型验证接口，正式训练后再用 `--enable-lora` 和 `--lora-modules` 加载权重。

```bash
uv venv --python 3.12 .venv-intent-serve
source .venv-intent-serve/bin/activate
uv pip install vllm --torch-backend=auto
vllm download-kernels
vllm serve Qwen/Qwen2.5-1.5B-Instruct --host 127.0.0.1 --port 8001
```

加载微调后的模型时运行以下命令。基础模型和适配器会以各自的模型名供评测调用。[vLLM LoRA 部署](https://docs.vllm.ai/en/stable/features/lora/)

```bash
vllm serve Qwen/Qwen2.5-1.5B-Instruct --host 127.0.0.1 --port 8001 \
  --enable-lora --lora-modules "dataquery-intent-sft=$PWD/intent-adapter"
```

如果 DataQuery 在本机运行，可以用 SSH 转发访问该私有接口。在本机保持转发会话打开，并确认 `/v1/models` 列出了 `dataquery-intent-sft`，再配置并重启 DataQuery。用 pilot 对比微调前后的意图路由、澄清和续接。

```powershell
ssh -N -L 8001:127.0.0.1:8001 user@server
```

```dotenv
INTENT_LLM_MODEL=dataquery-intent-sft
INTENT_LLM_BASE_URL=http://127.0.0.1:8001/v1
```

## 评测

离线回归：

```powershell
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p test_intent_clarification.py -v
```

检查消息保存后重载、同一会话补充、连续澄清、换话题、用户隔离、前端流格式、解析失败回退和解释类 SQL 阻止。

业务评测继续使用 `scripts/evaluation/my_evaluation.py` 或 `scripts/evaluation/my_rag_evaluation.py`。对原本要求必须执行 `run_sql` 的题，澄清仍可能被判为失败；题目缺少关键条件时应修正题目或另建澄清预期，不应仅为了提分跳过 SQL 检查。

评测时分别观察 SQL 结果、澄清是否必要、补充后任务是否正确恢复，以及新增的解析耗时。普通单题评测不模拟用户后续回答；多轮续接由专门回归用例覆盖。
