"""Contract tests against real Ragas 0.4.3 metrics with deterministic fake models."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
os.environ['RAGAS_DO_NOT_TRACK'] = 'true'


@unittest.skipUnless(importlib.util.find_spec('ragas'), 'Run in the separate Ragas environment')
class RagasAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_metric_interfaces_with_fake_structured_judge(self):
        from ragas.llms.base import InstructorBaseRagasLLM
        from ragas.embeddings.base import BaseRagasEmbedding
        from ragas.metrics.collections import ContextPrecision, ContextRecall, Faithfulness, AnswerRelevancy
        from evals.rag_score import score_rows

        class Judge(InstructorBaseRagasLLM):
            model = 'deterministic-test'
            def generate(self, prompt, response_model):
                name = response_model.__name__
                if name == 'StatementGeneratorOutput': value = {'statements': ['SalesYTD is stored.']}
                elif name == 'NLIStatementOutput': value = {'statements': [{'statement': 'SalesYTD is stored.', 'reason': 'given', 'verdict': 1}]}
                elif name == 'ContextRecallOutput': value = {'classifications': [{'statement': 'SalesYTD is stored.', 'reason': 'given', 'attributed': 1}]}
                elif name == 'AnswerRelevanceOutput': value = {'question': 'SalesYTD?', 'noncommittal': 0}
                else: value = {'reason': 'given', 'verdict': 1}
                return response_model.model_validate(value)
            async def agenerate(self, prompt, response_model):
                return self.generate(prompt, response_model)

        class Embeddings(BaseRagasEmbedding):
            def embed_text(self, text, **kwargs): return [1., 0.]
            async def aembed_text(self, text, **kwargs): return [1., 0.]

        judge = Judge()
        scorers = {'context_precision': ContextPrecision(llm=judge), 'context_recall': ContextRecall(llm=judge),
                   'faithfulness': Faithfulness(llm=judge), 'answer_relevancy': AnswerRelevancy(llm=judge, embeddings=Embeddings())}
        records = [{'id': 'contract', 'user_input': 'SalesYTD?', 'reference': 'SalesYTD is stored.',
                    'response': 'SalesYTD is stored.', 'retrieved_contexts': ['SalesYTD is stored.']}]
        rows = await score_rows(records, list(scorers), scorers)
        self.assertEqual(rows[0]['errors'], {})
        self.assertTrue(all(score > 0.99 for score in rows[0]['scores'].values()))

    async def test_actual_sdk_and_ragas_factories_construct_without_calls(self):
        from evals.rag_score import RagasScorers, METRICS
        with patch.dict(os.environ, {'RAGAS_JUDGE_API_KEY': 'offline-test', 'EMBEDDING_API_KEY': 'offline-test'}):
            scorers = RagasScorers(METRICS)
            self.assertEqual(set(scorers.metrics), set(METRICS))
            await scorers.close()


if __name__ == '__main__': unittest.main()
