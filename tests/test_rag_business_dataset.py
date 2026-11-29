"""Offline checks for source provenance, split integrity and negative labels."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from evals.rag_data import load_records, retrieval_diagnostics


class BusinessDatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.splits = {
            split: load_records(ROOT / f'src/evals/datasets/rag_business_{split}.jsonl')
            for split in ('dev', 'validation')
        }
        cls.rows = [row for rows in cls.splits.values() for row in rows]
        cls.by_id = {row['id']: row for row in cls.rows}
        cls.kb = {row['id']: row for row in map(json.loads,
            (ROOT / 'knowledge_base/adventureworks/rag_documents.jsonl').read_text(encoding='utf-8').splitlines())}

    def test_splits_and_unique_cases(self):
        self.assertEqual({k: len(v) for k, v in self.splits.items()}, {'dev': 20, 'validation': 10})
        self.assertEqual(len(self.by_id), 30)
        questions = [{r['user_input'] for r in rows} for rows in self.splits.values()]
        self.assertFalse(questions[0] & questions[1])
        for split, rows in self.splits.items():
            identities = {(r['user_input'], tuple(r['groups'])) for r in rows}
            self.assertEqual(len(identities), len(rows))
            self.assertTrue(all(r['split'] == split for r in rows))

    def test_references_resolve_to_versioned_local_sources(self):
        for row in self.rows:
            with self.subTest(row=row['id']):
                self.assertFalse(row['relevance_labels_complete'])
                for key in row['relevant_document_ids']:
                    self.assertIn(key, self.kb)
                for source in row['reference_sources']:
                    doc = self.kb[source['document_id']]
                    self.assertEqual(source['version'], doc['metadata']['version'])
                    self.assertEqual(source['path'], doc['metadata']['source'])
                    self.assertTrue((ROOT / 'knowledge_base/adventureworks' / source['path']).is_file())
                if row['answerability'] != 'access_denied':
                    self.assertTrue(row['reference'].strip())
                    self.assertTrue(row['reference_sources'])
                    self.assertTrue(row['relevant_document_ids'])

    def test_unknown_answers_are_not_empty_retrieval_contracts(self):
        unknowns = [r for r in self.rows if r['answerability'] == 'insufficient_information']
        self.assertEqual(len(unknowns), 4)
        for row in unknowns:
            self.assertTrue(row['requires_clarification'])
            self.assertFalse(row['expected_empty'])
            self.assertTrue(row['must_not_claim'])
            self.assertIsNone(retrieval_diagnostics(row)['empty_check'])

    def test_acl_controls_share_question_and_only_change_access(self):
        denied = [r for r in self.rows if r['answerability'] == 'access_denied']
        self.assertEqual(len(denied), 2)
        self.assertEqual({tuple(r['groups']) for r in denied}, {('user',), ()})
        self.assertTrue(all(doc['metadata']['allowed_groups'] == ['admin'] for doc in self.kb.values()))
        for row in denied:
            control = self.by_id[row['paired_case_id']]
            self.assertEqual(row['user_input'], control['user_input'])
            self.assertEqual(row['split'], control['split'])
            self.assertEqual(control['groups'], ['admin'])
            self.assertFalse(control['expected_empty'])
            self.assertTrue(row['expected_empty'])
            self.assertEqual(row['reference'], '')
            self.assertEqual(row['relevant_document_ids'], [])
            self.assertTrue(retrieval_diagnostics({**row, 'retrieved_contexts': []})['empty_check'])
            self.assertFalse(retrieval_diagnostics({**row, 'retrieved_contexts': ['leaked']})['empty_check'])

    def test_review_provenance_is_explicit(self):
        for row in self.rows:
            self.assertEqual(row['reference_origin'], 'ai_draft_from_local_kb')
            self.assertIn(row['review_status'], {'pending_human_review', 'human_reviewed'})
            self.assertTrue(row['expected_facts'])
            self.assertTrue(row['must_not_claim'])
            if row['review_status'] == 'human_reviewed':
                self.assertTrue(row.get('reviewed_by'))
                self.assertTrue(row.get('reviewed_at'))


if __name__ == '__main__':
    unittest.main()
