"""Validate labeled intent samples and export conversational SFT JSONL."""

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from pydantic import BaseModel, Field, ValidationError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))

from DataQuery.core.agent.intent import (  # noqa: E402
    IntentAnalysis, build_intent_prompt, is_reference_request, pending_task,
)
from DataQuery.core.storage import Message  # noqa: E402


PILOT = ROOT / 'src/evals/datasets/intent_pilot.jsonl'
DECISION_FIELDS = {
    'intent', 'confidence', 'continues_pending', 'missing_information', 'clarification_question',
}


class LabeledSample(BaseModel):
    id: str = Field(min_length=1)
    user_input: str = Field(min_length=1)
    history: list[Message]
    intent_analysis: dict[str, Any]
    expected: dict[str, Any] = Field(default_factory=dict)


def convert_sample(sample: LabeledSample) -> dict[str, list[dict[str, str]]]:
    if not sample.id.strip() or not sample.user_input.strip():
        raise ValueError('id and user_input must contain text')
    for item in sample.history:
        if item.role not in {'user', 'assistant', 'tool', 'system'}:
            raise ValueError('history contains an unsupported message role')
        if item.metadata.get('message_type') == 'clarification':
            if item.role != 'assistant' or pending_task([item]) is None:
                raise ValueError('a clarification in history needs an assistant role and resolved_user_message')
    missing_labels = DECISION_FIELDS.difference(sample.intent_analysis)
    if missing_labels:
        missing = ', '.join(sorted(missing_labels))
        raise ValueError(f'intent_analysis is missing explicit labels {missing}')

    analysis = IntentAnalysis.model_validate(sample.intent_analysis, strict=True)
    pending = pending_task(sample.history)
    if analysis.continues_pending and pending is None:
        raise ValueError('continues_pending=true requires a recoverable pending task in history')

    if analysis.needs_clarification:
        route = 'clarify'
    elif is_reference_request({'intent_analysis': analysis.model_dump()}):
        route = 'explain'
    else:
        route = {'query_data': 'query', 'general_chat': 'general_chat'}.get(analysis.intent, 'agent')
    checks = {
        'intent': analysis.intent,
        'needs_clarification': analysis.needs_clarification,
        'continues_pending': analysis.continues_pending,
        'route': route,
    }
    for key, value in checks.items():
        if key not in sample.expected:
            continue
        expected = sample.expected[key]
        if type(expected) is not type(value) or expected != value:
            raise ValueError(f'expected.{key} disagrees with intent_analysis and the runtime routing rules')

    return {
        'prompt': build_intent_prompt(sample.user_input, sample.history, pending),
        'completion': [{'role': 'assistant', 'content': analysis.model_dump_json()}],
    }


def convert_file(source: Path) -> list[dict[str, list[dict[str, str]]]]:
    if source.resolve() == PILOT.resolve():
        raise ValueError('intent_pilot.jsonl is reserved for evaluation. Use a separate labeled training file.')

    records = []
    ids = set()
    with source.open(encoding='utf-8-sig') as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                sample = LabeledSample.model_validate_json(line, strict=True)
                if sample.id in ids:
                    raise ValueError(f'duplicate sample ID {sample.id!r}')
                records.append(convert_sample(sample))
                ids.add(sample.id)
            except ValidationError as exc:
                issues = ', '.join(
                    f'{".".join(map(str, issue["loc"])) or "record"} {issue["msg"]}'
                    for issue in exc.errors(include_input=False)
                )
                raise ValueError(f'{source}:{line_number}: {issues}') from None
            except ValueError as exc:
                raise ValueError(f'{source}:{line_number}: {exc}') from None
    if not records:
        raise ValueError(f'{source} contains no samples')
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, help='Labeled source JSONL')
    parser.add_argument('--output', type=Path, help='New SFT JSONL file. Omit to validate only.')
    args = parser.parse_args()

    try:
        records = convert_file(args.input)
        if args.output is not None:
            with args.output.open('x', encoding='utf-8', newline='\n') as stream:
                for record in records:
                    stream.write(json.dumps(record, ensure_ascii=False) + '\n')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')

    print(f'Validated {len(records)} samples' + (f' and wrote {args.output}' if args.output else ''))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
