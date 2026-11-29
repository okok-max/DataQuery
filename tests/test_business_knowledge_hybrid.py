"""Hybrid retrieval regressions: exact fields, ranking, isolation and migration."""
from pathlib import Path
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from DataQuery.integrations.business_knowledge import BusinessKnowledgeConfig, KnowledgeHit, PgVectorKnowledgeStore
from DataQuery.integrations.business_knowledge.lexical import identifier_terms, index_terms, keyword_terms
from DataQuery.integrations.business_knowledge.store import fuse_rrf
from DataQuery.core.enhancer.business_knowledge import BusinessKnowledgeContextEnhancer
from DataQuery.core.llm import LlmMessage
from DataQuery.core.user import User


def hit(id, similarity=0.8, family=None, **kwargs):
    return KnowledgeHit(id, family or id, id, 'SalesYTD annual snapshot',
                        {'definition_id': family or id, 'source': 'guide.md'}, similarity, **kwargs)


class LexicalTests(unittest.TestCase):
    def test_fields_case_qualified_underscore_and_camel_names(self):
        names = identifier_terms('"sales"."SalesPerson" SalesYTD sales.salesperson order_qty SELECT FROM')
        self.assertIn('salesytd', names)
        self.assertIn('sales.salesperson', names)
        self.assertIn('salesperson', names)
        self.assertIn('order_qty', names)
        self.assertNotIn('select', names)
        self.assertIn('ytd', keyword_terms('SalesYTD'))

    def test_chinese_ngrams_match_phrase_inside_question(self):
        stored = keyword_terms('销售额与应收总额口径')
        query = keyword_terms('应收总额如何计算？')
        self.assertIn('应收总额', set(stored) & set(query))
        self.assertNotIn('额', stored)

    def test_index_includes_aliases_fields_metadata_without_acl(self):
        words, fields = index_terms('年度销售', 'sales.salesperson 的 SalesYTD', {
            'aliases': ['年初至今'], 'columns': ['TerritoryID'],
            'tables': ['sales.salesperson'], 'allowed_groups': ['privategroup'],
            'password': 'secretvalue',
        })
        self.assertIn('年初至今', words)
        self.assertIn('territoryid', fields)
        self.assertIn('salesytd', fields)
        self.assertNotIn('privategroup', words)
        self.assertNotIn('secretvalue', words)

    def test_rrf_promotes_shared_hit_and_keeps_cosine_separate(self):
        vector = [hit('vector-only'), hit('both', 0.7)]
        keyword = [hit('keyword-only', 0.05, keyword_score=5), hit('both', 0.7, keyword_score=3)]
        result = fuse_rrf(vector, keyword)
        self.assertEqual(result[0].id, 'both')
        self.assertAlmostEqual(result[0].rrf_score, 2 / 62)
        self.assertEqual(result[0].similarity, 0.7)
        self.assertEqual(result[0].keyword_score, 3)
        self.assertEqual(result[0].retrieval_sources, ('vector', 'keyword'))
        self.assertEqual((result[0].vector_rank, result[0].keyword_rank), (2, 2))
        self.assertEqual(vector[1].rrf_score, 0)

    def test_rrf_deduplicates_each_channel_and_stable_tie(self):
        result = fuse_rrf([hit('b'), hit('b')], [hit('a')])
        self.assertEqual([h.id for h in result], ['a', 'b'])
        self.assertAlmostEqual(result[1].rrf_score, 1 / 61)

    def test_rrf_constant_config_and_validation(self):
        with patch.dict('os.environ', {'BUSINESS_KNOWLEDGE_RRF_K': '80'}):
            self.assertEqual(BusinessKnowledgeConfig.from_env().rrf_k, 80)
        with self.assertRaises(ValueError):
            BusinessKnowledgeConfig(rrf_k=0)


class HybridTests(unittest.IsolatedAsyncioTestCase):
    def store(self):
        embedder = type('Embedder', (), {'embed': AsyncMock(return_value=[[1., 0.]])})()
        return PgVectorKnowledgeStore(BusinessKnowledgeConfig(dimensions=2), embedder)

    async def test_keyword_only_field_hit_survives_cosine_threshold(self):
        store = self.store()
        with patch.object(store, '_has_access', return_value=True), \
             patch.object(store, '_search', return_value=[hit('irrelevant', 0.1)]), \
             patch.object(store, '_search_keywords', return_value=[hit('SalesYTD', 0.05, keyword_score=4)]):
            result = await store.search('SalesYTD', [' admin ', 'admin'])
        self.assertEqual([h.id for h in result], ['SalesYTD'])
        self.assertEqual(result[0].retrieval_sources, ('keyword',))
        self.assertEqual(result[0].similarity, 0.05)
        store.embedder.embed.assert_awaited_once_with(['SalesYTD'])

    async def test_acl_preflight_prevents_both_channels_and_embedding(self):
        store = self.store()
        with patch.object(store, '_has_access', return_value=False), \
             patch.object(store, '_search') as vector, patch.object(store, '_search_keywords') as lexical:
            self.assertEqual(await store.search('SalesYTD', ['user']), [])
        store.embedder.embed.assert_not_awaited()
        vector.assert_not_called()
        lexical.assert_not_called()

    async def test_family_cap_applies_after_rrf_and_duplicates_once(self):
        store = self.store()
        candidates = [hit('a', family='sales'), hit('b', family='sales'),
                      hit('c', family='sales'), hit('d', family='inventory')]
        with patch.object(store, '_has_access', return_value=True), \
             patch.object(store, '_search', return_value=candidates), \
             patch.object(store, '_search_keywords', return_value=candidates):
            result = await store.search('sales', ['admin'])
        self.assertEqual([h.id for h in result], ['a', 'b', 'd'])

    async def test_vector_only_query_still_works(self):
        store = self.store()
        with patch.object(store, '_has_access', return_value=True), \
             patch.object(store, '_search', return_value=[hit('a')]), \
             patch.object(store, '_search_keywords', return_value=[]):
            result = await store.search('annual revenue', ['admin'])
        self.assertEqual(result[0].retrieval_sources, ('vector',))

    async def test_advisory_exposes_rrf_without_relabelling_cosine(self):
        h = hit('field', 0.05, rrf_score=1/61, retrieval_sources=('keyword',), keyword_rank=1, keyword_score=4)
        store = type('Store', (), {'search': AsyncMock(return_value=[h])})()
        enhancer = BusinessKnowledgeContextEnhancer(store)
        messages = [LlmMessage(role='user', content='SalesYTD', metadata={'request_id': 'r1'})]
        result = await enhancer.enhance_user_messages(messages, User(id='admin', group_memberships=['admin']))
        self.assertIn('cosine_similarity=0.050', result[-1].content)
        self.assertIn('retrieval=keyword', result[-1].content)
        self.assertEqual(len(result[-1].metadata['business_knowledge_contexts']), 1)
        self.assertIn(h.content, result[-1].metadata['business_knowledge_contexts'][0])
        source = result[-1].metadata['business_knowledge_sources'][0]
        self.assertAlmostEqual(source['rrf_score'], 1/61)
        self.assertEqual(source['keyword_rank'], 1)


if __name__ == '__main__':
    unittest.main()
