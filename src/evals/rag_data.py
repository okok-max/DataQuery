"""Portable JSONL contracts and deterministic RAG diagnostics (stdlib only)."""
import csv
import json
import math
from pathlib import Path
from statistics import mean


def load_records(path):
    path = Path(path)
    text = path.read_text(encoding='utf-8-sig')
    data = json.loads(text) if path.suffix == '.json' else [json.loads(line) for line in text.splitlines() if line.strip()]
    if not isinstance(data, list) or not data:
        raise ValueError('Expected a non-empty JSON list or JSONL file')
    ids = set()
    for record in data:
        if not isinstance(record, dict) or not isinstance(record.get('id'), str) or not record['id'].strip():
            raise ValueError('Every RAG sample needs a non-empty id')
        if record['id'] in ids:
            raise ValueError('Duplicate RAG sample id')
        ids.add(record['id'])
        query = record.get('user_input')
        if not isinstance(query, str) or not query.strip():
            raise ValueError('Every RAG sample needs user_input')
        for key in ('reference', 'response'):
            if record.get(key) is not None and not isinstance(record[key], str):
                raise ValueError(f'{key} must be a string or null')
        if 'sources' in record and (not isinstance(record['sources'], list) or any(not isinstance(s, dict) for s in record['sources'])):
            raise ValueError('sources must be a list of objects')
        for key in ('groups', 'relevant_document_ids', 'relevant_chunk_ids', 'retrieved_contexts', 'tool_contexts'):
            if key in record and (not isinstance(record[key], list) or any(not isinstance(v, str) or not v.strip() for v in record[key])):
                raise ValueError(f'{key} must be a list of non-empty strings')
    return data


def retrieval_diagnostics(record):
    if record.get('status') == 'error':
        return {'hit_at_k': None, 'mrr': None, 'recall_at_k': None, 'empty_check': None}
    sources = record.get('sources', [])
    chunk_labels = set(record.get('relevant_chunk_ids', []))
    labels = chunk_labels or set(record.get('relevant_document_ids', []))
    ids = [s.get('chunk_id' if chunk_labels else 'document_id') for s in sources]
    relevant = set(ids) & labels
    first = next((rank for rank, id in enumerate(ids, 1) if id in labels), None)
    return {
        'hit_at_k': int(bool(relevant)) if labels else None,
        'mrr': 1 / first if first else (0.0 if labels else None),
        # Non-exhaustive alternative documents are not a full recall gold set.
        'recall_at_k': len(relevant) / len(labels) if labels and record.get('relevance_labels_complete') else None,
        'empty_check': not bool(record.get('retrieved_contexts')) if record.get('expected_empty') else None,
    }


def write_records(path, records):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(''.join(json.dumps(r, ensure_ascii=False, allow_nan=False) + '\n' for r in records), encoding='utf-8')
    temp.replace(path)


def summarize(rows, names):
    result = {}
    for name in names:
        values = [row.get(name) for row in rows]
        valid = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(v)]
        result[name] = {'mean': mean(valid) if valid else None, 'scored': len(valid), 'missing': len(rows) - len(valid)}
    return result


def write_report(output, rows, metadata):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    write_records(output / 'scores.jsonl', rows)
    metric_names = sorted({k for row in rows for k in row.get('scores', {})})
    summary = {**metadata, 'samples': len(rows), 'metrics': summarize([r.get('scores', {}) for r in rows], metric_names),
               'retrieval': summarize([r.get('retrieval', {}) for r in rows], ['hit_at_k', 'mrr', 'recall_at_k', 'empty_check']),
               'errors': sum(bool(r.get('errors')) for r in rows)}
    (output / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    with (output / 'scores.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['id', 'user_input', *metric_names, 'hit_at_k', 'mrr', 'errors'])
        for row in rows:
            # Prevent spreadsheet formulas in user-controlled strings.
            safe = lambda value: "'" + value if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')) else value
            writer.writerow([safe(row['id']), safe(row['user_input']), *[row.get('scores', {}).get(m) for m in metric_names],
                             row.get('retrieval', {}).get('hit_at_k'), row.get('retrieval', {}).get('mrr'),
                             safe(json.dumps(row.get('errors', {}), ensure_ascii=False))])
    lines = ['# RAG evaluation', '', f"Samples: {len(rows)}; samples with errors: {summary['errors']}", '',
             '| Metric | Mean | Scored / total |', '|---|---:|---:|']
    for name, value in {**summary['metrics'], **summary['retrieval']}.items():
        score = f"{value['mean']:.4f}" if value['mean'] is not None else 'N/A'
        lines.append(f"| {name} | {score} | {value['scored']} / {len(rows)} |")
    lines.extend(['', 'Scores measure the supplied contexts/responses; they do not establish SQL execution correctness.',
                  'Missing/error scores are excluded from means and counted explicitly; smoke cases are not a held-out benchmark.'])
    (output / 'report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return summary
