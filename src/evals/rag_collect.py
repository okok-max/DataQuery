"""Collect actual selected KB blocks, optionally from the read-only SQL Agent."""
import asyncio
import inspect
import time
import uuid

from .rag_data import retrieval_diagnostics, write_records


class RequestCapture:
    """Last middleware: capture exactly what the model receives each iteration."""
    def __init__(self):
        self.turns = []

    async def before_llm_request(self, request):
        advisories = [m for m in request.messages if m.metadata.get('advisory_type') == 'business_knowledge']
        self.turns.append({
            'retrieved_contexts': [c for m in advisories for c in m.metadata.get('business_knowledge_contexts', [])],
            'sources': [s for m in advisories for s in m.metadata.get('business_knowledge_sources', [])],
            'tool_contexts': [m.content for m in request.messages if m.role == 'tool' and m.content.strip()],
        })
        return request

    async def after_llm_response(self, request, response):
        return response


async def retrieve_case(case, store, max_context_chars):
    from DataQuery.core.enhancer.business_knowledge import BusinessKnowledgeContextEnhancer
    from DataQuery.core.llm import LlmMessage
    from DataQuery.core.user import User
    # Search errors remain distinguishable from valid empty results in reports.
    class CaptureStore:
        error = None
        async def search(self, query, groups):
            try:
                return await store.search(query, groups)
            except Exception as exc:
                self.error = type(exc).__name__
                raise
    proxy = CaptureStore()
    enhancer = BusinessKnowledgeContextEnhancer(proxy, max_context_chars=max_context_chars)
    user = User(id=f"rag-{case['id']}", group_memberships=case['groups'])
    messages = [LlmMessage(role='user', content=case['user_input'], metadata={
        'request_id': str(uuid.uuid4()), 'conversation_id': f"rag-{case['id']}",
        'database_id': case.get('database_id', 'adventureworks'), 'dialect': case.get('dialect', 'postgres')})]
    started = time.perf_counter()
    result = await enhancer.enhance_user_messages(messages, user)
    advisory = next((m for m in result if m.metadata.get('advisory_type') == 'business_knowledge'), None)
    metadata = advisory.metadata if advisory else {}
    return {**case, 'mode': 'retrieve', 'status': 'error' if proxy.error else 'ok',
            'error_type': proxy.error, 'response': None, 'tool_contexts': [],
            'retrieved_contexts': metadata.get('business_knowledge_contexts', []),
            'sources': metadata.get('business_knowledge_sources', []),
            'latency_ms': (time.perf_counter() - started) * 1000}


async def collect_agent_case(case, runtime, timeout):
    from DataQuery.core.evaluation.base import SqlTestCase
    from DataQuery.core.user import User
    # Preserve even explicitly empty user groups (SqlTestCase otherwise falls
    # back to default memberships for an empty list).
    runtime.default_user = User(id=f"rag-{case['id']}", group_memberships=case['groups'])
    test = SqlTestCase(id=case['id'], query=case['user_input'], ground_truth_sql='',
                       database_id=case.get('database_id', 'adventureworks'), dialect=case.get('dialect', 'postgres'),
                       user_id=runtime.default_user.id, user_groups=case['groups'],
                       conversation_id=f"rag-{uuid.uuid4().hex}")
    if test.database_id != runtime.database_id or test.dialect != runtime.dialect:
        raise ValueError('RAG case database/dialect does not match evaluation runtime')
    session = await runtime.create_session(test)
    capture = RequestCapture()
    session.agent.llm_middlewares.append(capture)
    ui_error = False
    async def drain():
        nonlocal ui_error
        async for component in session.agent.send_message(session.request_context, test.query, conversation_id=session.conversation_id):
            if getattr(getattr(component, 'rich_component', None), 'title', '') == 'Error Processing Message':
                ui_error = True
    started = time.perf_counter()
    error = None
    try:
        await asyncio.wait_for(drain(), timeout)
    except Exception as exc:
        error = type(exc).__name__
    conversation = await session.conversation_store.get_conversation(session.conversation_id, session.user)
    answer = next((m.content for m in reversed(conversation.messages if conversation else [])
                   if m.role == 'assistant' and not m.tool_calls and m.content.strip()), None)
    if (ui_error or not answer) and not error:
        error = 'AgentResponseUnavailable'
    latest = capture.turns[-1] if capture.turns else {'retrieved_contexts': [], 'sources': [], 'tool_contexts': []}
    return {**case, **latest, 'mode': 'agent', 'status': 'error' if error else 'ok', 'error_type': error,
            'response': answer, 'context_trace': capture.turns,
            'latency_ms': (time.perf_counter() - started) * 1000}


async def collect(cases, output, *, agent=False, timeout=600, provider='deepseek'):
    rows, runtime = [], None
    import os
    from DataQuery.integrations.business_knowledge import BusinessKnowledgeConfig
    config = BusinessKnowledgeConfig.from_env()
    retrieval_config = {key: getattr(config, key) for key in (
        'namespace', 'model', 'dimensions', 'top_k', 'min_similarity', 'rrf_k', 'max_context_chars')}
    previous_enabled = os.environ.get('EVAL_BUSINESS_KNOWLEDGE_ENABLED')
    try:
        if agent:
            from evals.bootstrap import build_runtime_from_env
            os.environ['EVAL_BUSINESS_KNOWLEDGE_ENABLED'] = 'true'
            runtime = build_runtime_from_env(provider=provider)
            runtime.schema_sync_mode = 'reuse_existing'
            runtime.allow_write_sql = False
            runtime.agent_config.stream_responses = False
        else:
            from DataQuery.integrations.business_knowledge import PgVectorKnowledgeStore
            store = PgVectorKnowledgeStore(config)
        for case in cases:
            try:
                row = await collect_agent_case(case, runtime, timeout) if agent else await asyncio.wait_for(
                    retrieve_case(case, store, config.max_context_chars), timeout)
            except Exception as exc:
                row = {**case, 'status': 'error', 'error_type': type(exc).__name__, 'mode': 'agent' if agent else 'retrieve',
                       'response': None, 'retrieved_contexts': [], 'tool_contexts': [], 'sources': []}
            row['retrieval_config'] = retrieval_config
            row['generation_model'] = getattr(runtime.agent_llm_service, 'model', None) if runtime else None
            row['retrieval'] = retrieval_diagnostics(row)
            rows.append(row)
            write_records(output, rows)  # checkpoint after each case
            print(f"{case['id']}: {row['status']}", flush=True)
        return rows
    finally:
        if agent:
            if previous_enabled is None:
                os.environ.pop('EVAL_BUSINESS_KNOWLEDGE_ENABLED', None)
            else:
                os.environ['EVAL_BUSINESS_KNOWLEDGE_ENABLED'] = previous_enabled
        if runtime:
            if hasattr(runtime.schema_memory, 'close'):
                result = runtime.schema_memory.close()
                if inspect.isawaitable(result): await result
            client = getattr(runtime.agent_llm_service, '_client', None)
            if client and hasattr(client, 'close'): client.close()
