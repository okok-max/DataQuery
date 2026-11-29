"""Offline evaluation contracts; no model or database calls."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from evals.rag_data import load_records, retrieval_diagnostics, write_report
from evals.rag_score import metric_arguments, score_rows
from evals.rag_collect import RequestCapture
from evals.rag_cli import parser


def sample(**kwargs):
    return {'id': 'case-1', 'user_input': 'SalesYTD?', 'groups': ['admin'],
            'reference': 'Stored snapshot', 'response': 'It is stored.',
            'status': 'ok', 'retrieved_contexts': ['Stored snapshot'],
            'sources': [{'chunk_id': 'c1', 'document_id': 'd1'}], **kwargs}


class DataTests(unittest.TestCase):
    def test_smoke_cases_valid_and_access_is_explicit(self):
        path = Path(__file__).resolve().parents[1] / 'src/evals/datasets/rag_business_smoke.jsonl'
        rows = load_records(path)
        self.assertEqual(len(rows), 7)
        self.assertTrue(all('groups' in row for row in rows))
        self.assertTrue(rows[-1]['expected_empty'])

    def test_bad_groups_and_duplicate_ids_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / 'data.json'
            for rows in ([sample(groups='admin')], [sample(), sample()]):
                file.write_text(json.dumps(rows), encoding='utf-8')
                with self.assertRaises(ValueError): load_records(file)

    def test_hit_mrr_and_recall_are_distinct(self):
        row = sample(relevant_document_ids=['d1', 'd2'], sources=[{'document_id': 'wrong'}, {'document_id': 'd1'}])
        result = retrieval_diagnostics(row)
        self.assertEqual((result['hit_at_k'], result['mrr'], result['recall_at_k']), (1, 0.5, None))
        row['relevance_labels_complete'] = True
        self.assertEqual(retrieval_diagnostics(row)['recall_at_k'], 0.5)

    def test_duplicate_chunks_do_not_inflate_document_recall(self):
        row = sample(relevant_document_ids=['d1', 'd2'], relevance_labels_complete=True,
                     sources=[{'document_id': 'd1'}, {'document_id': 'd1'}])
        self.assertEqual(retrieval_diagnostics(row)['recall_at_k'], 0.5)

    def test_errors_are_not_successful_empty_retrieval(self):
        row = sample(status='error', expected_empty=True, retrieved_contexts=[])
        self.assertIsNone(retrieval_diagnostics(row)['empty_check'])

    def test_no_reference_skips_reference_metrics(self):
        self.assertEqual(metric_arguments('context_precision', sample(reference=''))[1], 'missing_reference')
        self.assertEqual(metric_arguments('context_precision', sample(reference=None))[1], 'missing_reference')

    def test_faithfulness_uses_actual_sql_tool_evidence_only_for_answer(self):
        row = sample(tool_contexts=['SQL result: count=17'])
        args, _ = metric_arguments('faithfulness', row)
        self.assertEqual(args['retrieved_contexts'], ['Stored snapshot', 'SQL result: count=17'])
        args, _ = metric_arguments('context_precision', row)
        self.assertEqual(args['retrieved_contexts'], ['Stored snapshot'])

    def test_expected_empty_is_not_sent_to_judge(self):
        self.assertIsNone(metric_arguments('faithfulness', sample(expected_empty=True))[0])

    def test_reports_count_missing_and_neutralize_csv_formulas(self):
        with tempfile.TemporaryDirectory() as directory:
            rows = [{'id': 'a', 'user_input': '=bad()', 'scores': {'faithfulness': 1.}, 'retrieval': {}, 'errors': {}},
                    {'id': 'b', 'user_input': 'q', 'scores': {'faithfulness': None}, 'retrieval': {}, 'errors': {'faithfulness': 'TimeoutError'}}]
            result = write_report(directory, rows, {})
            self.assertEqual(result['metrics']['faithfulness'], {'mean': 1., 'scored': 1, 'missing': 1})
            self.assertEqual(result['errors'], 1)
            self.assertIn("'=bad()", (Path(directory) / 'scores.csv').read_text(encoding='utf-8-sig'))

    def test_cli_keeps_collection_and_scoring_separate(self):
        args = parser().parse_args(['score', '--input', 'samples.jsonl', '--metrics', 'context_recall'])
        self.assertEqual(args.metrics, ['context_recall'])
        self.assertEqual(args.max_concurrency, 1)


class ScoringTests(unittest.IsolatedAsyncioTestCase):
    async def test_injected_metric_gets_collection_arguments(self):
        metric = SimpleNamespace(ascore=AsyncMock(return_value=SimpleNamespace(value=0.75)))
        rows = await score_rows([sample()], ['context_recall'], {'context_recall': metric})
        self.assertEqual(rows[0]['scores']['context_recall'], 0.75)
        self.assertEqual(metric.ascore.await_args.kwargs['reference'], 'Stored snapshot')

    async def test_nonfinite_failure_is_null_and_sanitized(self):
        metric = SimpleNamespace(ascore=AsyncMock(return_value=SimpleNamespace(value=float('nan'))))
        rows = await score_rows([sample()], ['faithfulness'], {'faithfulness': metric})
        self.assertIsNone(rows[0]['scores']['faithfulness'])
        self.assertEqual(rows[0]['errors']['faithfulness'], 'ValueError')

    async def test_provider_error_is_not_saved_verbatim(self):
        metric = SimpleNamespace(ascore=AsyncMock(side_effect=RuntimeError('private key connection details')))
        rows = await score_rows([sample()], ['faithfulness'], {'faithfulness': metric})
        self.assertNotIn('private key', json.dumps(rows))
        self.assertEqual(rows[0]['errors']['faithfulness'], 'RuntimeError')

    async def test_missing_response_skips_generation_scores(self):
        metric = SimpleNamespace(ascore=AsyncMock())
        rows = await score_rows([sample(response=None)], ['faithfulness'], {'faithfulness': metric})
        self.assertEqual(rows[0]['skipped']['faithfulness'], 'missing_response')
        metric.ascore.assert_not_awaited()

    async def test_empty_positive_context_has_zero_recall_not_fake_perfect(self):
        rows = await score_rows([sample(retrieved_contexts=[])], ['context_recall'], {})
        self.assertEqual(rows[0]['scores']['context_recall'], 0.)

    async def test_capture_uses_admitted_blocks_not_candidate_list(self):
        capture = RequestCapture()
        message = SimpleNamespace(role='user', content='combined advisory', metadata={
            'advisory_type': 'business_knowledge', 'business_knowledge_contexts': ['selected block'],
            'business_knowledge_sources': [{'chunk_id': 'selected'}]})
        tool = SimpleNamespace(role='tool', content='Actual SQL result', metadata={})
        request = SimpleNamespace(messages=[message, tool])
        self.assertIs(await capture.before_llm_request(request), request)
        self.assertEqual(capture.turns[-1]['retrieved_contexts'], ['selected block'])
        self.assertEqual(capture.turns[-1]['tool_contexts'], ['Actual SQL result'])


if __name__ == '__main__': unittest.main()
