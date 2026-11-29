"""Business RAG contract tests; no external embedding, database or chat calls."""
import asyncio
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'src'))
from DataQuery.integrations.business_knowledge import BusinessKnowledgeConfig, KnowledgeChunk, KnowledgeHit, PgVectorKnowledgeStore, load_chunks
from DataQuery.core.enhancer.business_knowledge import BusinessKnowledgeContextEnhancer, build_business_knowledge_enhancer
from DataQuery.core.enhancer.default import _find_last_user_message
from DataQuery.core.llm import LlmMessage
from DataQuery.core.llm import LlmRequest
from DataQuery.core.middleware.sql_governance import SqlGovernanceMiddleware
from DataQuery.core.agent.sql_governance import SqlGovernanceManager
from DataQuery.core.user import User

ROOT=Path(__file__).resolve().parents[1]


def hit(content='指标说明：销售额是商品折后金额。', id='chunk-1'):
    return KnowledgeHit(id,'doc-1','销售额定义',content,{'source':'topics/02_sales_amount.md','version':'0.1.0','review_status':'draft'},0.8)


class FakeStore:
    def __init__(self, hits=None, fail=False):
        self.hits=[hit()] if hits is None else hits
        self.calls=[]
        self.fail=fail
    async def search(self, query, groups):
        self.calls.append((query,list(groups)))
        await asyncio.sleep(0)
        if self.fail: raise ConnectionError('unavailable')
        return self.hits


def messages(request='r1', **metadata):
    return [LlmMessage(role='user',content='订单销售额怎么计算？',metadata={
        'request_id':request,'conversation_id':'c1',**metadata})]


class ChunkTests(unittest.TestCase):
    def test_real_source_sections_and_sql_are_stable_and_complete(self):
        path=ROOT/'knowledge_base/adventureworks/rag_documents.jsonl'
        chunks=load_chunks(path)
        self.assertGreater(len(chunks),34)
        self.assertEqual([c.id for c in chunks],[c.id for c in load_chunks(path)])
        examples=[c for c in chunks if c.metadata['knowledge_type']=='sql_example']
        self.assertEqual(len(examples),17)
        self.assertTrue(all('SELECT' in c.content for c in examples))
        self.assertTrue(all(c.metadata['allowed_groups']==['admin'] for c in chunks))
        self.assertTrue(all(len(c.content)<=4000 for c in chunks))
        self.assertEqual(len({c.id for c in chunks}),len(chunks))
        self.assertFalse(any('## SQL 示例与验证状态' in c.content for c in chunks))

    def test_missing_acl_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'docs.jsonl'
            path.write_text(json.dumps({'id':'d','title':'t','content':'## 规则\n说明','metadata':{}}),encoding='utf-8')
            with self.assertRaisesRegex(ValueError,'allowed_groups'):load_chunks(path)

    def test_acl_change_invalidates_row_hash(self):
        a=KnowledgeChunk('c','d','title','content',{'allowed_groups':['admin']})
        b=replace(a,metadata={'allowed_groups':['user']})
        self.assertNotEqual(a.content_hash,b.content_hash)

    def test_configuration_hides_secrets_and_fingerprints_model(self):
        a=BusinessKnowledgeConfig(api_key='test-secret',password='test-password')
        self.assertNotIn('test-secret',repr(a)); self.assertNotIn('test-password',repr(a))
        self.assertNotEqual(a.fingerprint,replace(a,model='another-model').fingerprint)
        self.assertEqual(a.fingerprint,replace(a,api_key='rotated').fingerprint)
        with self.assertRaises(ValueError): BusinessKnowledgeConfig(table='bad;drop')


class EnhancerTests(unittest.IsolatedAsyncioTestCase):
    def user(self,id='u',groups=None):return User(id=id,group_memberships=['admin'] if groups is None else groups)

    async def test_finds_real_user_after_memory_or_runtime_advisory(self):
        original=messages()
        original.append(LlmMessage(role='user',content='memory snippet',metadata={'advisory_type':'memory'}))
        self.assertEqual(_find_last_user_message(original),'订单销售额怎么计算？')
        store=FakeStore(); enhancer=BusinessKnowledgeContextEnhancer(store)
        result=await enhancer.enhance_user_messages(original,self.user())
        self.assertEqual(store.calls[0][0],'订单销售额怎么计算？')
        self.assertEqual(len(original),2)
        self.assertEqual(result[-1].metadata['advisory_type'],'business_knowledge')
        self.assertIn('draft',result[-1].content)
        self.assertEqual(result[-1].metadata['business_knowledge_sources'][0]['source'],'topics/02_sales_amount.md')

    async def test_tool_iterations_reuse_request_cache_without_duplicate_advisory(self):
        store=FakeStore(); enhancer=BusinessKnowledgeContextEnhancer(store)
        first=await enhancer.enhance_user_messages(messages(),self.user())
        second=await enhancer.enhance_user_messages(first,self.user())
        self.assertEqual(len(store.calls),1)
        self.assertEqual(sum(m.metadata.get('advisory_type')=='business_knowledge' for m in second),1)
        await enhancer.enhance_user_messages(messages('r2'),self.user())
        self.assertEqual(len(store.calls),2)

    async def test_concurrent_identical_request_single_flight(self):
        store=FakeStore(); enhancer=BusinessKnowledgeContextEnhancer(store)
        await asyncio.gather(*[enhancer.enhance_user_messages(messages(),self.user()) for _ in range(3)])
        self.assertEqual(len(store.calls),1)

    async def test_cache_isolated_by_user_and_group_changes(self):
        store=FakeStore(); enhancer=BusinessKnowledgeContextEnhancer(store)
        await enhancer.enhance_user_messages(messages(),self.user('u1'))
        await enhancer.enhance_user_messages(messages(),self.user('u2'))
        await enhancer.enhance_user_messages(messages(),self.user('u1',['user']))
        self.assertEqual(len(store.calls),3)

    async def test_empty_groups_empty_question_or_other_database_skip(self):
        store=FakeStore(); enhancer=BusinessKnowledgeContextEnhancer(store)
        await enhancer.enhance_user_messages(messages(),self.user(groups=[]))
        await enhancer.enhance_user_messages([],self.user())
        await enhancer.enhance_user_messages(messages(database_id='other'),self.user())
        await enhancer.enhance_user_messages(messages(dialect='sqlite'),self.user())
        self.assertEqual(store.calls,[])

    async def test_failure_falls_back_and_is_cached_for_this_request(self):
        store=FakeStore(fail=True); enhancer=BusinessKnowledgeContextEnhancer(store)
        result=await enhancer.enhance_user_messages(messages(),self.user())
        await enhancer.enhance_user_messages(messages(),self.user())
        self.assertEqual(len(result),1); self.assertEqual(len(store.calls),1)

    async def test_context_budget_skips_whole_oversize_sql_chunk(self):
        store=FakeStore([hit('```sql\n'+'SELECT 1;\n'*100+'```')])
        enhancer=BusinessKnowledgeContextEnhancer(store,max_context_chars=800)
        result=await enhancer.enhance_user_messages(messages(),self.user())
        self.assertEqual(len(result),1)

    async def test_no_scope_no_cache_cross_turn(self):
        store=FakeStore(); enhancer=BusinessKnowledgeContextEnhancer(store)
        await enhancer.enhance_user_messages(messages(None),self.user())
        await enhancer.enhance_user_messages(messages(None),self.user())
        self.assertEqual(len(store.calls),2)

    async def test_store_checks_acl_before_embedding(self):
        embedder=type('Embedder',(),{'embed':AsyncMock()})()
        store=PgVectorKnowledgeStore(BusinessKnowledgeConfig(),embedder)
        with patch.object(store,'_has_access',return_value=False):
            self.assertEqual(await store.search('销售额',['user']),[])
        embedder.embed.assert_not_awaited()

    async def test_sql_governance_uses_question_not_retrieved_examples(self):
        manager=SqlGovernanceManager()
        middleware=SqlGovernanceMiddleware(manager)
        request=LlmRequest(messages=[*messages(),LlmMessage(role='user',content='Use RANK() OVER and GROUP BY ROLLUP',metadata={'advisory_type':'business_knowledge'})],
                           user=self.user(),metadata={'request_id':'r1','conversation_id':'c1'})
        await middleware.before_llm_request(request)
        state=await manager.get_state('c1')
        self.assertEqual(state.last_user_message,'订单销售额怎么计算？')

    async def test_index_reuses_vectors_and_does_not_mutate_on_embedding_failure(self):
        chunk=KnowledgeChunk('id','doc','title','content',{'allowed_groups':['admin']})
        embedder=type('Embedder',(),{'embed':AsyncMock(return_value=[[1.0,0.0]])})()
        store=PgVectorKnowledgeStore(BusinessKnowledgeConfig(dimensions=2),embedder)
        with patch.object(store,'_initialize'),patch.object(store,'_existing_hashes',return_value={'id':chunk.content_hash}),patch.object(store,'_save',return_value=0) as save:
            result=await store.index([chunk])
            self.assertEqual(result['embedded'],0); embedder.embed.assert_not_awaited()
            save.assert_called_once()
        embedder.embed.side_effect=RuntimeError('provider failed')
        with patch.object(store,'_initialize'),patch.object(store,'_existing_hashes',return_value={}),patch.object(store,'_save') as save:
            with self.assertRaises(RuntimeError): await store.index([chunk])
            save.assert_not_called()


if __name__=='__main__':unittest.main()
