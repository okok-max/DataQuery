"""DataQuery backend launcher."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
SRC_DIR = SCRIPT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from DataQuery.runtime_paths import load_repo_env, resolve_data_dir

load_repo_env()

CONVERSATIONS_DIR = resolve_data_dir("DATAQUERY_CONVERSATIONS_DIR", "conversations")
QUERY_RESULTS_DIR = resolve_data_dir("DATAQUERY_QUERY_RESULTS_DIR", "query_results")
MAX_TOOL_ITERATIONS = int(os.getenv("MAX_TOOL_ITERATIONS", "25"))

from DataQuery.core import Agent, AgentConfig, ToolRegistry  # noqa: E402
from DataQuery.core.agent import (  # noqa: E402
    build_schema_governance_stack,
    build_sql_governance_stack,
)
from DataQuery.core.enhancer import (  # noqa: E402
    CompositeLlmContextEnhancer,
    DefaultLlmContextEnhancer,
    build_business_knowledge_enhancer,
)
from DataQuery.core.enricher import SchemaRetrieveContextEnricher  # noqa: E402
from DataQuery.core.llm.context_budget import ContextBudget  # noqa: E402
from DataQuery.core.recovery import ExponentialBackoffStrategy  # noqa: E402
from DataQuery.core.user import RequestContext, User, UserResolver  # noqa: E402
from DataQuery.core.workflow import (  # noqa: E402
    CompositeWorkflowHandler,
    DefaultWorkflowHandler,
    SchemaInitWorkflow,
    SchemaManagementWorkflow,
)
from DataQuery.capabilities import SchemaSyncEngine  # noqa: E402
from DataQuery.capabilities.schema_management import (  # noqa: E402
    build_enrich_response_format,
)
from DataQuery.integrations.agentmemory import (  # noqa: E402
    Mem0AgentMemory,
    create_config_from_env,
)
from DataQuery.integrations.auditlogger import PostgresAuditLogger  # noqa: E402
from DataQuery.integrations.llmservice import OpenAILlmService  # noqa: E402
from DataQuery.integrations.local import FileSystemConversationStore  # noqa: E402
from DataQuery.integrations.local import LocalFileSystem as SqlResultFileSystem  # noqa: E402
from DataQuery.integrations.observer import PrometheusObservabilityProvider  # noqa: E402
from DataQuery.integrations.schemamemory import (  # noqa: E402
    Mem0VectorConfig,
    Neo4jConfig,
    Neo4jMem0SchemaMemory,
)
from DataQuery.integrations.schemamanagement import (  # noqa: E402
    Neo4jMem0SchemaManagementService,
)
from DataQuery.integrations.schemaextractor import PostgresSchemaExtractor  # noqa: E402
from DataQuery.integrations.sqlrunner import PostgresRunner  # noqa: E402
from DataQuery.server.fastapi import DataQueryFastAPIServer  # noqa: E402
from DataQuery.tools import (  # noqa: E402
    ListFilesTool,
    PipInstallTool,
    LocalFileSystem,
    ReadFileTool,
    RunPythonFileTool,
    RunSqlTool,
    SaveQuestionToolArgsTool,
    SaveTextMemoryTool,
    SchemaRetrieveTool,
    SearchFilesTool,
    SearchSavedCorrectToolUsesTool,
    VisualizeDataTool,
    WriteFileTool,
)
from DataQuery.rls_registry import RLSToolRegistry  # noqa: E402


BUSINESS_SCHEMAS = ["person", "humanresources", "production", "purchasing", "sales"]
DEEPSEEK_EXTRA_BODY = {"thinking": {"type": "disabled"}}
DEFAULT_AGENT_HOST = os.getenv("DATAQUERY_AGENT_HOST", "0.0.0.0")
DEFAULT_AGENT_PORT = int(os.getenv("DATAQUERY_AGENT_PORT", "8000"))


class SimpleUserResolver(UserResolver):
    async def resolve_user(self, request_context: RequestContext) -> User:
        return User(
            id="admin",
            username=os.getenv("DATAQUERY_DEMO_USERNAME", "admin"),
            email="admin@dataquery",
            group_memberships=["admin", "user"],
        )


def register_tools(
    registry: ToolRegistry,
    schema_memory: Neo4jMem0SchemaMemory,
    postgres_config: dict[str, Any],
) -> None:
    results_file_system = LocalFileSystem(working_directory=str(QUERY_RESULTS_DIR))

    core_tools = [
        (
            RunSqlTool(
                sql_runner=PostgresRunner(**postgres_config),
                file_system=SqlResultFileSystem(working_directory=QUERY_RESULTS_DIR),
            ),
            ["user", "admin"],
        ),
        (SchemaRetrieveTool(schema_memory=schema_memory), ["user", "admin"]),
    ]
    memory_tools = [
        (SaveQuestionToolArgsTool(), ["user", "admin"]),#保存一次工具的用法。 把「用户问题、工具名、调用参数」写入记忆。
        (SearchSavedCorrectToolUsesTool(), ["user", "admin"]),#	查找相似问题以前是怎么做的。 例如这次问「查上个月各地区销售额」，就可以搜索历史用法，拿到匹配的问题、工具名和参数。模型可以参考原来的表关联，再按本轮要求调整日期。
        (SaveTextMemoryTool(), ["user", "admin"]),#保存一条自由文本。 例如「这个报表默认按订单所属销售区域分组」。它接收的主要参数是 content，适合保存偏好、约定或上下文
    ]
    python_tools = [
        (RunPythonFileTool(), ["admin"]),
        (PipInstallTool(), ["admin"]),
    ]
    file_tools = [
        (ListFilesTool(), ["admin"]),
        (SearchFilesTool(), ["admin"]),
        (ReadFileTool(), ["admin"]),
        (WriteFileTool(), ["admin"]),
    ]
    visualize_tools = [(VisualizeDataTool(file_system=results_file_system), ["admin"])]

    for tool_list in [core_tools, memory_tools, python_tools, file_tools, visualize_tools]:
        for tool, groups in tool_list:
            registry.register_local_tool(tool, access_groups=groups)


from DataQuery.core.agent.intent import build_intent_analyzer


def build_agent() -> Agent:
    postgres_config = {
        "host": os.getenv("DATAQUERY_POSTGRES_HOST", "localhost"),
        "port": int(os.getenv("DATAQUERY_POSTGRES_PORT", "5432")),
        "database": os.getenv("DATAQUERY_POSTGRES_DATABASE", "adventureworks"),
        "user": os.getenv("DATAQUERY_POSTGRES_USER", "postgres"),
        "password": os.getenv("DATAQUERY_POSTGRES_PASSWORD", ""),
    }
    audit_config = {
        **postgres_config,
        "database": os.getenv("DATAQUERY_AUDIT_POSTGRES_DATABASE", "postgres"),
    }
    recovery_strategy = ExponentialBackoffStrategy()

    llm_service = OpenAILlmService(
        model="deepseek-v4-flash",
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_BASE_URL"),
        error_recovery_strategy=recovery_strategy,
        extra_body=DEEPSEEK_EXTRA_BODY,
        context_budget=ContextBudget(
            context_window_tokens=int(os.getenv("DATAQUERY_CONTEXT_WINDOW_TOKENS", "1048576")),
            reserved_output_tokens=int(os.getenv("DATAQUERY_RESERVED_OUTPUT_TOKENS", "8192")),
            trigger_ratio=float(os.getenv("DATAQUERY_CONTEXT_BUDGET_TRIGGER_RATIO", "0.9")),
        ),
    )
    schema_enrich_llm_service = OpenAILlmService(
        model="deepseek-v4-flash",
        api_key=os.getenv("DEEPSEEK_API_KEY"),
        base_url=os.getenv("DEEPSEEK_BASE_URL"),
        response_format=build_enrich_response_format(),
        error_recovery_strategy=recovery_strategy,
        extra_body=DEEPSEEK_EXTRA_BODY,
    )

    agent_memory = Mem0AgentMemory(config=create_config_from_env())#agent记忆
    schema_memory = Neo4jMem0SchemaMemory(#模式记忆
        neo4j_config=Neo4jConfig.from_env(),
        mem0_config=Mem0VectorConfig.from_env(),
    )

    schema_management_service = Neo4jMem0SchemaManagementService(#模式管理服务 表结构记忆的管理服务：在表结构已经提取、保存之后，负责查看、编辑、检查完整度，以及用 AI 补充业务说明。
        schema_memory=schema_memory,
        llm_service=llm_service,
        structured_llm_service=schema_enrich_llm_service,
    )

    workflow_handler = CompositeWorkflowHandler(#组合模式：工作流处理器，组合了多个工作流处理器
        [
            DefaultWorkflowHandler(),#帮助、状态、记忆等内置操作
            SchemaInitWorkflow(#初始化工作流
                #Mem0 向量层把表结构和业务描述转成可检索文本，默认用 pgvector 存向量；Neo4j 图层保存表、字段和外键关系，并记录对应的向量 ID
                schema_sync_engine=SchemaSyncEngine(#把抽取到的信息写入 schema_memory # agent_memory 用于构造保存操作所需的 ToolContext
                    schema_memory,
                    agent_memory,
                    request_delay=1.0,
                    save_retry_attempts=3,
                    save_retry_delay=1.0,
                    max_consecutive_failures=5,
                    max_consecutive_same_errors=3,
                    max_consecutive_transient_failures=8,
                    resume_existing_tables=True,
                ),
                extractor=PostgresSchemaExtractor(#从 PostgreSQL 抽取表、列、主键、外键等信息。
                    **postgres_config,
                    allowed_schemas=BUSINESS_SCHEMAS,
                ),
            ),
            SchemaManagementWorkflow(schema_management_service=schema_management_service),#识别命令、检查权限、组织展示内容列表、详情、业务描述补全
        ]
    )

    schema_governance = build_schema_governance_stack()#模式治理
    sql_governance = build_sql_governance_stack()#治理逻辑和业务逻辑解耦
    enhancer = CompositeLlmContextEnhancer(#LLM会话增强
        [DefaultLlmContextEnhancer(agent_memory=agent_memory)]
    )
    business_knowledge = build_business_knowledge_enhancer()
    if business_knowledge is not None:
        enhancer.add(business_knowledge)

    conversation_store = FileSystemConversationStore(base_dir=str(CONVERSATIONS_DIR))#会话存储
    context_enrichers = [#上下文增强  在生成 SQL 之前，从会话历史里检索和模式（schema）相关的信息，补充到上下文中。
        SchemaRetrieveContextEnricher(conversation_store=conversation_store)
    ]

    registry = RLSToolRegistry(#SQL 工具的执行前检查与改写入口。它接收模型准备调用的工具参数，决定三件事：
# - 允许：参数通过检查，继续执行。
# - 改写：加入用户地区过滤条件，再继续检查。
# - 拒绝：返回 ToolRejection，不执行这条 SQL。
        audit_logger=PostgresAuditLogger(#把审计事件保存到 PostgreSQL 的记录器。它帮助你事后查询：谁调用了什么工具、是否允许访问、执行是否成功、耗时多久，以及相关会话和请求。
            **audit_config,
            table_name="audit_events",
            schema_name="public",
        ),
    )
    register_tools(registry, schema_memory, postgres_config)

    agent_config = AgentConfig(
        max_tool_iterations=MAX_TOOL_ITERATIONS,
        schema_search_default_threshold=0.4,
    )

    return Agent(
        llm_service=llm_service,
        tool_registry=registry,
        user_resolver=SimpleUserResolver(),
        agent_memory=agent_memory,
        config=agent_config,
        schema_memory=schema_memory,
        schema_management_service=schema_management_service,
        conversation_store=conversation_store,
        workflow_handler=workflow_handler,
        hooks=[schema_governance.hook, sql_governance.hook],
        llm_middlewares=[schema_governance.middleware, sql_governance.middleware],
        llm_context_enhancer=enhancer,
        context_enrichers=context_enrichers,
        error_recovery_strategy=recovery_strategy,
        schema_governance_manager=schema_governance.manager,
        intent_analyzer=build_intent_analyzer(llm_service),
        observability_provider=PrometheusObservabilityProvider(),
    )


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Run the DataQuery backend server")
    parser.add_argument("--host", default=DEFAULT_AGENT_HOST, help="Backend bind host")
    parser.add_argument("--port", type=int, default=DEFAULT_AGENT_PORT, help="Backend port")
    args = parser.parse_args()

    agent = build_agent()
    server = DataQueryFastAPIServer(agent)
    print(f"✅ Server started on {args.host}:{args.port}")
    server.run(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
