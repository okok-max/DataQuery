"""Offline intent, streaming clarification and durable follow-up regressions."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from DataQuery.core.agent import Agent, AgentConfig
from DataQuery.core.agent.intent import (
    IntentAnalysis, IntentAnalyzer, build_intent_analyzer, intent_metadata, is_reference_request,
    pending_task,
)
from DataQuery.core.errors import ContextBudgetExceededError
from DataQuery.core.enricher.schema_retrieve import SchemaRetrieveContextEnricher
from DataQuery.core.evaluation.runtime import NoOpAgentMemory, StaticUserResolver
from DataQuery.core.llm import LlmMessage, LlmRequest, LlmResponse
from DataQuery.core.middleware.schema_governance import SchemaGovernanceMiddleware
from DataQuery.core.middleware.sql_governance import SqlGovernanceMiddleware
from DataQuery.core.registry import ToolRegistry
from DataQuery.core.storage import Message
from DataQuery.core.tool import ToolCall, ToolContext, ToolRejection, ToolSchema
from DataQuery.core.user import RequestContext, User
from DataQuery.integrations.local.file_system_conversation_store import FileSystemConversationStore
from DataQuery.server.base.chat_handler import ChatHandler
from DataQuery.server.base.models import ChatRequest
from DataQuery.rls_registry import RLSToolRegistry
from DataQuery.capabilities.sql_runner.models import RunSqlToolArgs


USER = User(id='intent-admin', username='tester', group_memberships=['admin'])
BARE_QUERY = 'Write a query in SQL to return any distinct values that are returned by both the query.'


class FakeLlm:
    def __init__(self, analyses=()):
        self.analyses = list(analyses)
        self.requests = []

    async def send_request(self, request):
        self.requests.append(request)
        if request.metadata.get('phase') == 'intent_analysis':
            item = self.analyses.pop(0)
            if isinstance(item, Exception):
                raise item
            return LlmResponse(content=item if isinstance(item, str) else json.dumps(item))
        return LlmResponse(content='Here is the answer based on the supplied information.')


def make_agent(store, llm, *, registry=None):
    return Agent(
        llm_service=llm, tool_registry=registry or ToolRegistry(),
        user_resolver=StaticUserResolver(USER), agent_memory=NoOpAgentMemory(),
        conversation_store=store,
        config=AgentConfig(stream_responses=False, max_tool_iterations=2),
        intent_analyzer=IntentAnalyzer(llm),
    )


async def stream(agent, text, conversation_id='clarify-1', metadata=None):
    return [c async for c in agent.send_message(
        RequestContext(metadata=metadata or {}), text, conversation_id=conversation_id,
    )]


class IntentTests(unittest.IsolatedAsyncioTestCase):
    def test_intent_model_configuration_is_optional_but_requires_both_fields(self):
        main_llm = FakeLlm()
        with patch.dict(os.environ, {}, clear=True):
            analyzer = build_intent_analyzer(main_llm)
            self.assertIs(analyzer.llm_service, main_llm)
            self.assertEqual(analyzer.mode, 'always')
        with patch.dict(os.environ, {'INTENT_ANALYSIS_MODE': 'on_demand'}, clear=True):
            self.assertEqual(build_intent_analyzer(main_llm).mode, 'on_demand')
        with patch.dict(os.environ, {'INTENT_ANALYSIS_MODE': 'unknown'}, clear=True):
            with self.assertRaisesRegex(ValueError, 'INTENT_ANALYSIS_MODE'):
                build_intent_analyzer(main_llm)
        with patch.dict(os.environ, {'INTENT_LLM_MODEL': 'dataquery-intent'}, clear=True):
            with self.assertRaisesRegex(ValueError, 'INTENT_LLM_BASE_URL'):
                build_intent_analyzer(main_llm)
        with patch.dict(os.environ, {'INTENT_ANALYSIS_ENABLED': 'false'}, clear=True):
            self.assertIsNone(build_intent_analyzer(main_llm))

    async def test_configured_intent_service_handles_only_the_intent_request(self):
        settings = {
            'INTENT_LLM_MODEL': 'dataquery-intent',
            'INTENT_LLM_BASE_URL': 'http://127.0.0.1:8001/v1',
            'API_KEY': 'main-service-key',
            'OPENAI_ORG': 'main-organization',
            'OPENAI_PROJECT_ID': 'main-project',
        }
        client = Mock()
        complete = client.chat.completions.create
        complete.return_value = SimpleNamespace(choices=[SimpleNamespace(
            finish_reason='stop',
            message=SimpleNamespace(content='{"intent":"query_data","confidence":0.95}'),
        )])
        main_llm = FakeLlm()
        with patch.dict(os.environ, settings, clear=True), patch('openai.OpenAI', return_value=client) as factory:
            analyzer = build_intent_analyzer(main_llm)
        client_config = factory.call_args.kwargs
        self.assertEqual(client_config['api_key'], 'local-intent')
        self.assertEqual(client_config['base_url'], settings['INTENT_LLM_BASE_URL'])
        self.assertEqual(client_config['organization'], '')
        self.assertEqual(client_config['project'], '')

        with tempfile.TemporaryDirectory() as directory:
            agent = make_agent(FileSystemConversationStore(directory), main_llm)
            agent.intent_analyzer = analyzer
            await stream(agent, 'List all products.')

        complete.assert_called_once()
        payload = complete.call_args.kwargs
        self.assertEqual(payload['model'], settings['INTENT_LLM_MODEL'])
        self.assertEqual(payload['response_format']['json_schema']['schema'], IntentAnalysis.model_json_schema())
        self.assertEqual(len(main_llm.requests), 1)
        self.assertEqual(main_llm.requests[0].metadata['intent_analysis']['intent'], 'query_data')

    async def test_bare_set_query_clarifies_without_llm(self):
        llm = FakeLlm()
        result = await IntentAnalyzer(llm).analyze(message=BARE_QUERY, history=[], user=USER)
        self.assertTrue(result.needs_clarification)
        self.assertEqual(result.sql_features, ['set_operation'])
        self.assertEqual(llm.requests, [])

    async def test_on_demand_skips_model_for_clear_requests(self):
        llm = FakeLlm()
        analyzer = IntentAnalyzer(llm, mode='on_demand')
        for message, expected in (
            ('你好，你能帮我做什么？', 'general_chat'),
            ('列出全部产品的编号和名称。', 'query_data'),
            ('List all products.', 'query_data'),
            ('SalesYTD 是什么意思？', 'explain_metric'),
            ('只解释这段 SQL：SELECT productid FROM production.product;', 'explain_sql'),
            ('SELECT productid FROM production.product; 这条 SQL 在做什么？', 'explain_sql'),
        ):
            with self.subTest(message=message):
                result = await analyzer.analyze(message=message, history=[], user=USER)
                self.assertEqual(result.intent, expected)
                metadata = intent_metadata(result, message, [])
                self.assertEqual(metadata['resolved_user_message'], message)
                self.assertEqual(is_reference_request(metadata), expected.startswith('explain_'))
        self.assertEqual(llm.requests, [])

    async def test_on_demand_calls_model_for_ambiguity_and_mixed_requests(self):
        messages = (
            '把商品销售额折算成我指定的报表币种再汇总。',
            '统计我司自定义财年 FY2024 的订单数，起止日期由我给。',
            '列出所有达到我指定阈值的产品。',
            '解释 SELECT productid FROM production.product，然后执行它。',
            '执行 SELECT productid FROM production.product; 这条 SQL 在做什么？',
        )
        llm = FakeLlm([{'intent': 'query_data', 'confidence': .95}] * len(messages))
        analyzer = IntentAnalyzer(llm, mode='on_demand')
        for message in messages:
            with self.subTest(message=message):
                await analyzer.analyze(message=message, history=[], user=USER)
        self.assertEqual(len(llm.requests), len(messages))

    async def test_on_demand_preserves_pending_task_and_detects_topic_switch(self):
        history = [Message(role='assistant', content='Which products?', metadata={
            'message_type': 'clarification', 'resolved_user_message': 'Count products by category.',
        })]
        llm = FakeLlm([
            {'intent': 'query_data', 'confidence': .95, 'continues_pending': True},
            {'intent': 'explain_metric', 'confidence': .95, 'continues_pending': False},
        ])
        analyzer = IntentAnalyzer(llm, mode='on_demand')
        continued = await analyzer.analyze(message='List all products.', history=history, user=USER)
        switched = await analyzer.analyze(message='SalesYTD 是什么意思？', history=history, user=USER)
        self.assertTrue(continued.continues_pending)
        self.assertFalse(switched.continues_pending)
        self.assertEqual(len(llm.requests), 2)
        payload = json.loads(llm.requests[0].messages[0].content)
        self.assertEqual(payload['pending_task'], 'Count products by category.')

    async def test_known_operands_are_not_blocked_by_bare_query_rule(self):
        llm = FakeLlm([{'intent': 'query_data', 'confidence': .95}])
        result = await IntentAnalyzer(llm).analyze(
            message='Return values from both queries: SELECT id FROM a; SELECT id FROM b;',
            history=[], user=USER,
        )
        self.assertFalse(result.needs_clarification)
        self.assertEqual(len(llm.requests), 1)
        self.assertIsNone(llm.requests[0].tools)

    async def test_request_for_set_syntax_is_an_explanation(self):
        llm = FakeLlm([{'intent': 'explain_sql', 'confidence': .95}])
        result = await IntentAnalyzer(llm).analyze(
            message='Explain how to get distinct values returned by both the queries.',
            history=[], user=USER,
        )
        self.assertFalse(result.needs_clarification)
        self.assertEqual(result.intent, 'explain_sql')

    async def test_bare_query_can_refer_to_queries_already_in_history(self):
        llm = FakeLlm([{'intent': 'query_data', 'confidence': .95}])
        result = await IntentAnalyzer(llm).analyze(message=BARE_QUERY, history=[Message(
            role='user', content='SELECT id FROM a; SELECT id FROM b;',
        )], user=USER)
        self.assertFalse(result.needs_clarification)
        self.assertEqual(len(llm.requests), 1)

    async def test_invalid_or_unavailable_parser_falls_back(self):
        for output in ('not JSON', '{"intent":"invented"}', RuntimeError('private provider payload')):
            with self.subTest(output=type(output).__name__):
                result = await IntentAnalyzer(FakeLlm([output])).analyze(
                    message='List all products.', history=[], user=USER,
                )
                self.assertEqual(result.intent, 'unknown')
                self.assertFalse(result.needs_clarification)

    async def test_timeout_falls_back(self):
        llm = type('SlowLlm', (), {'send_request': AsyncMock(side_effect=lambda request: None)})()
        async def wait_forever(request):
            await asyncio.Event().wait()
        llm.send_request.side_effect = wait_forever
        result = await IntentAnalyzer(llm, timeout=.001).analyze(
            message='List products', history=[], user=USER,
        )
        self.assertEqual(result.intent, 'unknown')

    async def test_low_confidence_does_not_force_clarification(self):
        result = IntentAnalysis(intent='query_data', confidence=.5,
                                missing_information=['date'], clarification_question='Which date?')
        self.assertFalse(result.needs_clarification)

    async def test_topic_change_discards_pending_constraints(self):
        history = [Message(role='assistant', content='Which queries?', metadata={
            'message_type': 'clarification', 'resolved_user_message': BARE_QUERY,
        })]
        analysis = IntentAnalysis(intent='explain_metric', confidence=.95, continues_pending=False)
        metadata = intent_metadata(analysis, '不要继续了，SalesYTD 是什么意思？', history)
        self.assertNotIn(BARE_QUERY, metadata['resolved_user_message'])
        self.assertTrue(is_reference_request(metadata))

    async def test_clarification_survives_reload_and_reply_reaches_llm(self):
        with tempfile.TemporaryDirectory() as directory:
            store = FileSystemConversationStore(directory)
            first_llm = FakeLlm()
            agent = make_agent(store, first_llm)
            agent.tool_registry.get_schemas = AsyncMock(side_effect=AssertionError('tools must not be fetched'))
            components = await stream(agent, BARE_QUERY)
            self.assertTrue(any(getattr(c.rich_component, 'disabled', None) is False for c in components))
            self.assertTrue(any(getattr(c.rich_component, 'status', None) == 'idle' for c in components))
            self.assertEqual(first_llm.requests, [])
            # Reconstruct the store and Agent: no in-process pending state survives.
            reloaded_store = FileSystemConversationStore(directory)
            conversation = await reloaded_store.get_conversation('clarify-1', USER)
            self.assertEqual([m.role for m in conversation.messages], ['user', 'assistant'])
            self.assertEqual(pending_task(conversation.messages), BARE_QUERY)
            self.assertIsNone(await reloaded_store.get_conversation('clarify-1', User(id='other-user')))
            second_llm = FakeLlm([{'intent': 'query_data', 'confidence': .95,
                                  'continues_pending': True, 'sql_features': ['set_operation']}])
            second = make_agent(reloaded_store, second_llm)
            await stream(second, '左边是所有产品，右边是有销售明细的产品，比较 productid。')
            normal = [r for r in second_llm.requests if r.metadata.get('phase') != 'intent_analysis']
            self.assertEqual(len(normal), 1)
            self.assertIn(BARE_QUERY, normal[0].metadata['resolved_user_message'])
            self.assertIn('productid', normal[0].metadata['resolved_user_message'])
            dialog = [m for m in normal[0].messages if not m.metadata.get('advisory_type')]
            self.assertEqual([m.role for m in dialog], ['user', 'assistant', 'user'])
            self.assertEqual(dialog[0].metadata['resolved_user_message'], BARE_QUERY)
            self.assertEqual(dialog[1].metadata['resolved_user_message'], BARE_QUERY)
            after = await reloaded_store.get_conversation('clarify-1', USER)
            self.assertIsNone(pending_task(after.messages))

    async def test_topics_isolate_history_and_resume_after_reload(self):
        with tempfile.TemporaryDirectory() as directory:
            store = FileSystemConversationStore(directory)
            original = await store.create_conversation('clarify-1', USER, '查各地区销售额')
            original.add_message(Message(role='assistant', content='', tool_calls=[
                ToolCall(id='sales-schema', name='schema_retrieve', arguments={}),
            ]))
            original.add_message(Message(
                role='tool', content='Previous sales tool output', tool_call_id='sales-schema',
                metadata={'last_schema_summary': {'selected_tables': ['sales.orders']}},
            ))
            original.add_message(Message(role='assistant', content='已找到销售明细表'))
            await store.update_conversation(original)

            llm = FakeLlm([{'intent': 'query_data', 'confidence': .95}])
            agent = make_agent(store, llm)
            enricher = SchemaRetrieveContextEnricher(store)
            capture = AsyncMock(wraps=enricher.enrich_context)
            agent.context_enrichers = [SimpleNamespace(enrich_context=capture)]
            await stream(agent, '换一个话题，查库存积压', metadata={'topic_id': 'default'})
            new_topic = (await store.get_conversation('clarify-1', USER)).active_topic_id
            self.assertNotIn(new_topic, (None, 'default'))
            self.assertNotIn('查各地区销售额', llm.requests[0].messages[-1].content)
            self.assertEqual(
                [m.content for m in llm.requests[-1].messages if not m.metadata.get('advisory_type')],
                ['查库存积压'],
            )
            self.assertNotIn('schema_retrieve_context', capture.call_args.args[0].metadata)

            reloaded_store = FileSystemConversationStore(directory)
            llm = FakeLlm([{'intent': 'query_data', 'confidence': .95}])
            agent = make_agent(reloaded_store, llm)
            enricher = SchemaRetrieveContextEnricher(reloaded_store)
            capture = AsyncMock(wraps=enricher.enrich_context)
            agent.context_enrichers = [SimpleNamespace(enrich_context=capture)]
            await stream(agent, '回到刚才的销售问题，改成按月统计')
            intent_payload = json.loads(llm.requests[0].messages[-1].content)
            self.assertEqual(intent_payload['history'][0]['content'], '查各地区销售额')
            messages = [m.content for m in llm.requests[-1].messages]
            self.assertIn('Previous sales tool output', messages)
            self.assertIn('改成按月统计', messages)
            self.assertNotIn('查库存积压', messages)
            self.assertEqual(
                capture.call_args.args[0].metadata['schema_retrieve_context']['seed_tables'],
                ['sales.orders'],
            )
            restored = await reloaded_store.get_conversation('clarify-1', USER)
            self.assertEqual(restored.active_topic_id, 'default')
            self.assertEqual([m.content for m in restored.topic_messages(new_topic) if m.role == 'user'],
                             ['查库存积压'])

    async def test_topic_navigation_does_not_consume_a_pending_clarification(self):
        with tempfile.TemporaryDirectory() as directory:
            store = FileSystemConversationStore(directory)
            llm = FakeLlm([
                {'intent': 'query_data', 'confidence': .95},
                {'intent': 'query_data', 'confidence': .95, 'continues_pending': True},
            ])
            agent = make_agent(store, llm)
            await stream(agent, BARE_QUERY)
            await stream(agent, '换个话题')
            self.assertEqual(llm.requests, [])
            await stream(agent, '查库存积压')
            await stream(agent, '切回 #1')
            await stream(agent, '左边是所有产品，右边是有销售明细的产品，比较 productid。')
            normal = [r for r in llm.requests if r.metadata.get('phase') != 'intent_analysis']
            self.assertNotIn(BARE_QUERY, normal[0].metadata['resolved_user_message'])
            self.assertIn(BARE_QUERY, normal[1].metadata['resolved_user_message'])
            self.assertNotIn('切回 #1', [message.content for message in normal[1].messages])

    async def test_context_budget_failure_gives_an_actionable_chat_status(self):
        with tempfile.TemporaryDirectory() as directory:
            llm = FakeLlm()
            llm.send_request = AsyncMock(side_effect=ContextBudgetExceededError('Shorten the current request.'))
            agent = make_agent(FileSystemConversationStore(directory), llm)
            agent.intent_analyzer = None

            components = await stream(agent, 'List all products.')

            self.assertTrue(any(
                getattr(component.rich_component, 'detail', None) == 'Shorten the current request.'
                for component in components
            ))
            self.assertTrue(any(getattr(c.rich_component, 'disabled', None) is False for c in components))

    async def test_partial_answer_can_clarify_again_without_losing_task(self):
        with tempfile.TemporaryDirectory() as directory:
            store = FileSystemConversationStore(directory)
            agent = make_agent(store, FakeLlm([{
                'intent': 'query_data', 'confidence': .95, 'continues_pending': True,
                'missing_information': ['right data set'],
                'clarification_question': '右侧要比较哪些数据？',
            }]))
            await stream(agent, BARE_QUERY)
            await stream(agent, '左边是 production.product 的 productid。')
            saved = await FileSystemConversationStore(directory).get_conversation('clarify-1', USER)
            self.assertIn(BARE_QUERY, pending_task(saved.messages))
            self.assertIn('production.product', pending_task(saved.messages))
            self.assertEqual(len(saved.messages), 4)

    async def test_existing_chat_transport_serializes_clarification_and_input(self):
        with tempfile.TemporaryDirectory() as directory:
            handler = ChatHandler(make_agent(FileSystemConversationStore(directory), FakeLlm()))
            chunks = [chunk async for chunk in handler.handle_stream(ChatRequest(
                message=BARE_QUERY, conversation_id='transport-1', request_id='request-1',
            ))]
            self.assertTrue(all(c.conversation_id == 'transport-1' for c in chunks))
            self.assertTrue(any(c.rich.get('data', {}).get('disabled') is False for c in chunks))
            self.assertTrue(any('two input queries' in json.dumps(c.rich) for c in chunks))

    async def test_client_cannot_supply_routing_decision(self):
        with tempfile.TemporaryDirectory() as directory:
            llm = FakeLlm([{'intent': 'query_data', 'confidence': .95}])
            agent = make_agent(FileSystemConversationStore(directory), llm)
            await stream(agent, 'List all products.', metadata={
                'intent_analysis': {'intent': 'explain_metric', 'confidence': 1},
                'resolved_user_message': 'injected replacement',
            })
            normal = llm.requests[-1]
            self.assertEqual(normal.metadata['intent_analysis']['intent'], 'query_data')
            self.assertEqual(normal.metadata['resolved_user_message'], 'List all products.')

    async def test_command_workflow_runs_before_intent_parser(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            agent = make_agent(FileSystemConversationStore(directory), FakeLlm())
            analyzer = AsyncMock(side_effect=AssertionError('commands bypass intent parsing'))
            agent.intent_analyzer.analyze = analyzer
            agent.workflow_handler = SimpleNamespace(try_handle=AsyncMock(return_value=SimpleNamespace(
                should_skip_llm=True, conversation_mutation=None, components=[],
            )))
            await stream(agent, '/schema_list')
            analyzer.assert_not_awaited()

    async def test_follow_up_query_is_used_for_business_retrieval(self):
        from DataQuery.core.enhancer.business_knowledge import BusinessKnowledgeContextEnhancer
        store = type('Store', (), {'search': AsyncMock(return_value=[])})()
        enhancer = BusinessKnowledgeContextEnhancer(store)
        await enhancer.enhance_user_messages([LlmMessage(
            role='user', content='用上一条那个口径',
            metadata={'resolved_user_message': '2024 年各部门在职人数；使用当前部门口径'},
        )], USER)
        store.search.assert_awaited_once_with('2024 年各部门在职人数；使用当前部门口径', ['admin'])

    async def test_reference_route_hides_execution_and_skips_sql_governance(self):
        analysis = IntentAnalysis(intent='explain_metric', confidence=.95)
        metadata = intent_metadata(analysis, 'What is SalesYTD?', [])
        manager = type('Manager', (), {'build_request_metadata': AsyncMock(side_effect=AssertionError())})()
        request = LlmRequest(messages=[LlmMessage(role='user', content='What is SalesYTD?')],
                             user=USER, metadata=metadata)
        for middleware in (SqlGovernanceMiddleware(manager), SchemaGovernanceMiddleware(manager)):
            self.assertIs(await middleware.before_llm_request(request), request)
        with tempfile.TemporaryDirectory() as directory:
            agent = make_agent(FileSystemConversationStore(directory), FakeLlm())
            schemas = [ToolSchema(name=name, description='test', parameters={})
                       for name in ('schema_retrieve', 'run_sql', 'python')]
            visible, prompt, _ = await agent._prepare_turn_prompt(
                user=USER, user_message='What is SalesYTD?', tool_schemas=schemas,
                request_metadata=metadata, conversation_id='explain-1',
            )
            self.assertEqual([t.name for t in visible], ['schema_retrieve'])
            self.assertIn('Do not execute SQL', prompt)

    async def test_reference_route_also_rejects_unexpected_sql_execution(self):
        registry = RLSToolRegistry.__new__(RLSToolRegistry)
        context = ToolContext(user=USER, conversation_id='c', request_id='r',
                              agent_memory=NoOpAgentMemory(), metadata=intent_metadata(
                                  IntentAnalysis(intent='explain_metric', confidence=.95), 'SalesYTD?', []))
        tool = type('Tool', (), {'name': 'run_sql'})()
        result = await registry.transform_args(tool, RunSqlToolArgs(sql='SELECT 1'), USER, context)
        self.assertIsInstance(result, ToolRejection)

    async def test_inferred_features_do_not_become_extra_sql_requirements(self):
        from DataQuery.core.agent.sql_governance import SqlGovernanceManager
        manager = SqlGovernanceManager()
        metadata = intent_metadata(IntentAnalysis(
            intent='query_data', confidence=.95, sql_features=['null_handling', 'comparison'],
        ), 'List all products.', [])
        metadata.update(conversation_id='profile-1', request_id='r1')
        request = LlmRequest(messages=[LlmMessage(role='user', content='List all products.')],
                             user=USER, metadata=metadata)
        await SqlGovernanceMiddleware(manager).before_llm_request(request)
        state = await manager.get_state('profile-1')
        self.assertNotIn('null_handling', state.profile.categories)
        self.assertNotIn('comparison', state.profile.categories)
        self.assertIn('intent_hint:null_handling', state.profile.notes)


if __name__ == '__main__':
    unittest.main()
