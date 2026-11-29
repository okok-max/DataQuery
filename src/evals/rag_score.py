"""Ragas collections API adapter, independent of DataQuery runtime imports."""
import asyncio
import hashlib
from importlib.metadata import version
import json
import math
import os
import time

from .rag_data import retrieval_diagnostics, write_report

METRICS = ('context_precision', 'context_recall', 'faithfulness', 'answer_relevancy')


def env(*names, default=''):
    return next((os.environ[n] for n in names if os.environ.get(n)), default)


class RagasScorers:
    def __init__(self, names):
        # Set before importing ragas; keep evaluation local except explicitly
        # configured model requests. No dependency on a hosted Ragas account.
        os.environ['RAGAS_DO_NOT_TRACK'] = 'true'
        from openai import AsyncOpenAI
        from ragas.llms import llm_factory
        from ragas.metrics.collections import ContextPrecision, ContextRecall, Faithfulness, AnswerRelevancy
        self.clients = []
        key = env('RAGAS_JUDGE_API_KEY', 'DEEPSEEK_API_KEY')
        if not key:
            raise ValueError('Set RAGAS_JUDGE_API_KEY or DEEPSEEK_API_KEY')
        self.model = env('RAGAS_JUDGE_MODEL', 'DEEPSEEK_LLM_MODEL', default='deepseek-v4-flash')
        base = env('RAGAS_JUDGE_BASE_URL', 'DEEPSEEK_BASE_URL', default='https://api.deepseek.com')
        client = AsyncOpenAI(api_key=key, base_url=base, timeout=45, max_retries=1)
        self.clients.append(client)
        kwargs = {'temperature': 0.01, 'max_tokens': 4096}
        if 'deepseek' in base.lower():
            kwargs['extra_body'] = {'thinking': {'type': 'disabled'}}
        llm = llm_factory(self.model, client=client, **kwargs)
        classes = {'context_precision': ContextPrecision, 'context_recall': ContextRecall, 'faithfulness': Faithfulness}
        self.metrics = {name: classes[name](llm=llm) for name in names if name in classes}
        if 'answer_relevancy' in names:
            from ragas.embeddings.base import embedding_factory
            embedding_key = env('BUSINESS_KNOWLEDGE_EMBEDDING_API_KEY', 'EMBEDDING_API_KEY', 'OPENAI_API_KEY')
            if not embedding_key:
                raise ValueError('Answer relevancy requires configured BGE embedding credentials')
            embeddings_client = AsyncOpenAI(api_key=embedding_key, timeout=45, max_retries=1,
                base_url=env('BUSINESS_KNOWLEDGE_EMBEDDING_BASE_URL', 'EMBEDDING_BASE_URL', 'MEM0_EMBEDDER_BASE_URL',
                             default='https://api.siliconflow.cn/v1'))
            self.clients.append(embeddings_client)
            embeddings = embedding_factory('openai', client=embeddings_client,
                model=env('BUSINESS_KNOWLEDGE_EMBEDDING_MODEL', 'EMBEDDING_MODEL', 'MEM0_EMBEDDER_MODEL', default='BAAI/bge-m3'))
            self.metrics['answer_relevancy'] = AnswerRelevancy(llm=llm, embeddings=embeddings)

    async def close(self):
        for client in self.clients:
            await client.close()


def metric_arguments(name, row):
    if row.get('status') == 'error':
        return None, 'collection_error'
    if row.get('expected_empty'):
        return None, 'empty_retrieval_contract_uses_deterministic_check'
    contexts = row.get('retrieved_contexts') or []
    if name in {'context_precision', 'context_recall'}:
        if not str(row.get('reference') or '').strip():
            return None, 'missing_reference'
        if not contexts:
            return None, 'empty_contexts'
        return {'user_input': row['user_input'], 'reference': row['reference'], 'retrieved_contexts': contexts}, None
    if not str(row.get('response') or '').strip():
        return None, 'missing_response'
    if name == 'answer_relevancy':
        return {'user_input': row['user_input'], 'response': row['response']}, None
    # SQL answers must be evaluated against the tool results the final LLM
    # actually saw as well as KB snippets. Keep these separate for retrieval metrics.
    evidence = [*contexts, *row.get('tool_contexts', [])]
    if not evidence:
        return None, 'missing_evidence'
    return {'user_input': row['user_input'], 'response': row['response'], 'retrieved_contexts': evidence}, None


async def score_rows(records, names, scorers, *, timeout=180, concurrency=1, checkpoint=None):
    semaphore = asyncio.Semaphore(concurrency)
    async def one(row):
        async with semaphore:
            result = {'id': row['id'], 'user_input': row['user_input'], 'scores': {}, 'skipped': {},
                      'errors': {}, 'retrieval': retrieval_diagnostics(row)}
            if row.get('status') == 'error':
                result['errors']['collection'] = row.get('error_type', 'CollectionError')
            started = time.perf_counter()
            for name in names:
                arguments, reason = metric_arguments(name, row)
                result['scores'][name] = None
                if reason:
                    result['skipped'][name] = reason
                    # A labelled positive case with no context has zero recall;
                    # precision/faithfulness remain undefined, not fabricated.
                    if name == 'context_recall' and reason == 'empty_contexts':
                        result['scores'][name] = 0.0
                    continue
                try:
                    metric = scorers[name]
                    response = await asyncio.wait_for(metric.ascore(**arguments), timeout)
                    value = float(response.value)
                    if not math.isfinite(value):
                        raise ValueError('Non-finite metric score')
                    result['scores'][name] = value
                except Exception as exc:
                    # Never persist raw provider errors, credentials or URLs.
                    result['errors'][name] = type(exc).__name__
            result['scoring_ms'] = (time.perf_counter() - started) * 1000
            print(f"{row['id']}: scoring complete", flush=True)
            if checkpoint:
                checkpoint(result)
            return result
    return await asyncio.gather(*(one(row) for row in records))


async def score(records, names, output, *, timeout=180, concurrency=1):
    needed = [name for name in names if any(metric_arguments(name, row)[0] is not None for row in records)]
    clients = RagasScorers(needed) if needed else None
    metadata = {'framework': 'ragas' if clients else 'deterministic_only',
                'input_sha256': hashlib.sha256(json.dumps(records, sort_keys=True, ensure_ascii=False).encode()).hexdigest(),
                'ragas_version': version('ragas') if clients else None,
                'judge_model': clients.model if clients else None, 'requested_metrics': names,
                'evidence_scope': 'selected KB contexts; faithfulness additionally includes final-request tool outputs'}
    completed = []
    def checkpoint(row):
        completed.append(row)
        write_report(output, completed, metadata)
    try:
        results = await score_rows(records, names, clients.metrics if clients else {},
                                   timeout=timeout, concurrency=concurrency, checkpoint=checkpoint)
        return write_report(output, results, metadata)
    finally:
        if clients:
            await clients.close()
