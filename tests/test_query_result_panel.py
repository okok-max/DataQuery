"""Exercise real tool -> Agent -> streaming payloads without a database or LLM."""
from pathlib import Path
import asyncio
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import pandas as pd
from DataQuery.capabilities.sql_runner import RunSqlToolArgs
from DataQuery.core.agent.agent import Agent
from DataQuery.core.agent.config import AgentConfig
from DataQuery.core.evaluation.runtime import NoOpAgentMemory
from DataQuery.core.llm import LlmResponse
from DataQuery.core.registry import ToolRegistry
from DataQuery.core.tool import ToolCall, ToolContext
from DataQuery.core.user import User
from DataQuery.core.user.request_context import RequestContext
from DataQuery.server.base.models import ChatStreamChunk
from DataQuery.tools.run_sql import RunSqlTool


class Files:
    async def write_file(self, *args, **kwargs):
        pass


class Runner:
    async def run_sql(self, args, context):
        await asyncio.sleep(0.002)
        if args.sql == 'bad':
            raise ValueError('simulated SQL failure')
        if args.sql == 'empty':
            return pd.DataFrame(columns=['id', 'name'])
        if args.sql == 'write':
            return pd.DataFrame({'rows_affected': [2]})
        return pd.DataFrame({'id': range(125), 'name': ['中文,"quoted"\ntext'] * 125})


class Resolver:
    async def resolve_user(self, context):
        return User(id='u1', username='tester', group_memberships=['admin'])


class Llm:
    def __init__(self, queries):
        self.queries = iter(queries)

    async def send_request(self, request):
        query = next(self.queries, None)
        if query is None:
            return LlmResponse(content='Completed.')
        return LlmResponse(tool_calls=[ToolCall(id=query, name='run_sql', arguments={'sql': query})])


class QueryResultPanelTests(unittest.IsolatedAsyncioTestCase):
    def context(self):
        return ToolContext(user=User(id='u1', username='tester'), conversation_id='c1', request_id='r1', agent_memory=NoOpAgentMemory())

    async def test_payload_pairs_actual_sql_full_rows_and_query_duration(self):
        tool = RunSqlTool(Runner(), Files())
        result = await tool.execute(self.context(), RunSqlToolArgs(sql='SELECT id, name FROM demo'))
        self.assertTrue(result.success)
        chunk = ChatStreamChunk.from_component(result.ui_component, 'c1', 'r1')
        data = chunk.rich['data']
        self.assertEqual(data['executed_sql'], result.metadata['executed_sql'])
        self.assertEqual(data['data'], result.metadata['results'])
        self.assertEqual(data['row_count'], 125)
        self.assertEqual(len(data['data']), 125)
        self.assertEqual(data['columns'], ['id', 'name'])
        self.assertGreater(data['execution_time_ms'], 0)
        self.assertEqual(data['execution_time_ms'], result.metadata['query_execution_time_ms'])
        self.assertEqual(data['output_file'], result.metadata['output_file'])
        self.assertIn('中文', chunk.model_dump_json())

    async def test_empty_results_keep_headers_sql_and_zero_rows(self):
        result = await RunSqlTool(Runner(), Files()).execute(self.context(), RunSqlToolArgs(sql='empty'))
        data = result.ui_component.rich_component.serialize_for_frontend()['data']
        self.assertEqual(data['data'], [])
        self.assertEqual(data['columns'], ['id', 'name'])
        self.assertEqual(data['column_count'], 2)
        self.assertEqual(data['row_count'], 0)
        self.assertEqual(data['executed_sql'], 'empty')

    async def test_write_and_error_results_remain_notifications(self):
        tool = RunSqlTool(Runner(), Files())
        for query, success in [('write', True), ('bad', False)]:
            result = await tool.execute(self.context(), RunSqlToolArgs(sql=query))
            self.assertEqual(result.success, success)
            self.assertEqual(result.ui_component.rich_component.type.value, 'notification')

    async def test_agent_replaces_same_turn_panel_but_keeps_new_turn_separate(self):
        registry = ToolRegistry()
        registry.register_local_tool(RunSqlTool(Runner(), Files()), access_groups=[])
        agent = Agent(llm_service=Llm(['SELECT 1', 'empty', 'bad']), tool_registry=registry,
                      user_resolver=Resolver(), agent_memory=NoOpAgentMemory(),
                      config=AgentConfig(stream_responses=False))
        async def collect(conversation):
            return [component async for component in agent.send_message(RequestContext(), 'Show query results', conversation_id=conversation)]
        components = await collect('conversation-1')
        panels = [c.rich_component for c in components if getattr(c.rich_component, 'executed_sql', None)]
        self.assertEqual(len(panels), 2)
        self.assertEqual(panels[0].id, panels[1].id)
        self.assertEqual(panels[0].lifecycle.value, 'create')
        self.assertEqual(panels[1].lifecycle.value, 'replace')
        self.assertEqual(panels[1].executed_sql, 'empty')
        agent.llm_service = Llm(['SELECT 2'])
        new_panels = [c.rich_component for c in await collect('conversation-1') if getattr(c.rich_component, 'executed_sql', None)]
        self.assertEqual(len(new_panels), 1)
        self.assertNotEqual(panels[0].id, new_panels[0].id)
        self.assertEqual(new_panels[0].lifecycle.value, 'create')


if __name__ == '__main__':
    unittest.main()
