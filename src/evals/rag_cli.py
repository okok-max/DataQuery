"""Separate retrieval/Agent collection and reproducible Ragas scoring commands."""
import argparse
import asyncio
from datetime import datetime, timezone
from importlib.metadata import version
import json
import os
from pathlib import Path
import uuid

from .rag_data import load_records, write_report

ROOT = Path(__file__).resolve().parents[2]


def parser():
    result = argparse.ArgumentParser(description='Collect real business RAG contexts and score with Ragas')
    result.add_argument('--env-file', type=Path, default=ROOT / '.env', help='Explicit configuration file; secrets are never printed')
    commands = result.add_subparsers(dest='command', required=True)
    for name in ('retrieve', 'collect'):
        command = commands.add_parser(name, help='Retrieve only' if name == 'retrieve' else 'Run isolated read-only SQL Agent and record final context')
        command.add_argument('--dataset', type=Path, default=ROOT / 'src/evals/datasets/rag_business_smoke.jsonl')
        command.add_argument('--output', type=Path, help='New samples.jsonl output file; existing files are not overwritten')
        command.add_argument('--limit', type=int, default=0)
        command.add_argument('--timeout', type=float, default=600)
        if name == 'collect':
            command.add_argument('--provider', default='deepseek', choices=['deepseek', 'minimax', 'openai'])
    command = commands.add_parser('score', help='Score previously collected JSONL; does not rerun Agent')
    command.add_argument('--input', type=Path, required=True)
    command.add_argument('--output-dir', type=Path)
    command.add_argument('--metrics', nargs='+', choices=['context_precision', 'context_recall', 'faithfulness', 'answer_relevancy', 'retrieval'],
                         default=['context_precision', 'context_recall', 'faithfulness', 'answer_relevancy'])
    command.add_argument('--limit', type=int, default=0)
    command.add_argument('--timeout', type=float, default=180)
    command.add_argument('--max-concurrency', type=int, default=1)
    commands.add_parser('doctor', help='Verify isolated Ragas collections API and configured credentials without model calls')
    return result


def new_output():
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return ROOT / 'eval_output/rag_evaluation' / f'{stamp}_{uuid.uuid4().hex[:6]}'


async def run(args):
    if args.command == 'doctor':
        os.environ['RAGAS_DO_NOT_TRACK'] = 'true'
        from ragas.metrics.collections import ContextPrecision, ContextRecall, Faithfulness, AnswerRelevancy
        print(json.dumps({'ragas': version('ragas'), 'metrics': [c.__name__ for c in (ContextPrecision, ContextRecall, Faithfulness, AnswerRelevancy)],
                          'judge_key_configured': bool(os.getenv('RAGAS_JUDGE_API_KEY') or os.getenv('DEEPSEEK_API_KEY')),
                          'model_calls': 0}))
        return
    if args.limit < 0 or args.timeout <= 0:
        raise ValueError('limit must be non-negative and timeout positive')
    records = load_records(args.input if args.command == 'score' else args.dataset)
    if args.limit:
        records = records[:args.limit]
    if args.command == 'score':
        if not 1 <= args.max_concurrency <= 8:
            raise ValueError('Scoring concurrency must be between 1 and 8')
        for row in records:
            if 'retrieved_contexts' not in row:
                raise ValueError('Score requires collected samples with retrieved_contexts, not the question dataset')
        from .rag_score import score
        output = args.output_dir or new_output()
        if output.exists() and any(output.iterdir()):
            raise ValueError('Report output directory must be new or empty')
        metrics = [name for name in dict.fromkeys(args.metrics) if name != 'retrieval']
        summary = await score(records, metrics, output, timeout=args.timeout, concurrency=args.max_concurrency)
        print(json.dumps({'report_dir': str(output.resolve()), 'summary': summary}, ensure_ascii=False))
    else:
        if any('groups' not in row for row in records):
            raise ValueError('Collection cases must explicitly specify groups')
        from .rag_collect import collect
        output = args.output or new_output() / 'samples.jsonl'
        if output.exists():
            raise ValueError('Collected output file already exists; choose a new path')
        rows = await collect(records, output, agent=args.command == 'collect', timeout=args.timeout,
                             provider=getattr(args, 'provider', 'deepseek'))
        write_report(output.parent / 'retrieval_report', [
            {'id': r['id'], 'user_input': r['user_input'], 'retrieval': r['retrieval'], 'scores': {},
             'errors': {'collection': r['error_type']} if r.get('status') == 'error' else {}} for r in rows],
             {'mode': args.command, 'generation_called': args.command == 'collect'})
        print(json.dumps({'samples': str(output.resolve()), 'cases': len(rows),
                          'errors': sum(r['status'] == 'error' for r in rows)}, ensure_ascii=False))


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    from dotenv import load_dotenv
    load_dotenv(args.env_file, override=True)
    os.environ['RAGAS_DO_NOT_TRACK'] = 'true'
    try:
        asyncio.run(run(args))
    except ImportError:
        cli.exit(1, 'Missing dependencies: use the Agent environment for retrieve/collect and the Ragas environment for score/doctor.\n')
    except Exception as exc:
        cli.exit(1, f'RAG evaluation failed ({type(exc).__name__}); check configuration, input format and output path.\n')


if __name__ == '__main__': main()
