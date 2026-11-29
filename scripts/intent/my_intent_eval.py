"""Compare a local Qwen base model and LoRA adapter on DataQuery intent samples."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
REPO_INTENT = REPO_ROOT / 'src/DataQuery/core/agent/intent.py'
INTENT_FILE = REPO_INTENT if REPO_INTENT.is_file() else SCRIPT_DIR / 'intent.py'
ROOT = REPO_ROOT if INTENT_FILE == REPO_INTENT else SCRIPT_DIR
if not INTENT_FILE.is_file():
    raise SystemExit('Copy src/DataQuery/core/agent/intent.py next to my_intent_eval.py.')
sys.path.insert(0, str(INTENT_FILE.parent))

from intent import (  # noqa: E402
    Intent, IntentAnalysis, build_intent_prompt, is_reference_request, pending_task,
)

ROUTES = {'query_data': 'query', 'general_chat': 'general_chat'}
METRICS = ('valid_intent_json', 'intent', 'route', 'needs_clarification', 'continues_pending')
MAX_INTENT_OUTPUT_TOKENS = 1600
REQUIRED_OUTPUT_FIELDS = {
    'intent', 'confidence', 'missing_information', 'clarification_question', 'continues_pending',
}


class HistoryMessage(BaseModel):
    """The conversation fields consumed by the shared intent helpers."""

    role: Literal['user', 'assistant', 'system', 'tool']
    content: str
    metadata: dict = Field(default_factory=dict)


class ExpectedDecision(BaseModel):
    model_config = ConfigDict(extra='allow')

    intent: Intent
    route: Literal['query', 'clarify', 'explain', 'general_chat', 'agent']
    needs_clarification: bool
    continues_pending: bool


class PilotCase(BaseModel):
    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    user_input: str = Field(min_length=1)
    history: list[HistoryMessage]
    expected: ExpectedDecision


def load_cases(path: Path) -> list[PilotCase]:
    cases = []
    seen_ids = set()
    with path.open(encoding='utf-8-sig') as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                case = PilotCase.model_validate_json(line, strict=True)
                if case.id in seen_ids:
                    raise ValueError(f'duplicate sample ID {case.id!r}')
                if case.expected.continues_pending and pending_task(case.history) is None:
                    raise ValueError('continues_pending requires a pending task in history')
            except ValueError as exc:
                raise ValueError(f'{path}:{line_number}: {exc}') from None
            cases.append(case)
            seen_ids.add(case.id)
    if not cases:
        raise ValueError(f'{path} contains no pilot samples')
    return cases


def parse_intent_output(raw_output: str, *, strict: bool = False) -> IntentAnalysis:
    text = raw_output.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text, flags=re.I).strip()
    analysis = IntentAnalysis.model_validate_json(text, strict=strict)
    missing = REQUIRED_OUTPUT_FIELDS - analysis.model_fields_set
    if missing:
        raise ValueError(f'Missing decision fields: {", ".join(sorted(missing))}')
    return analysis


def score_output(raw_output: str, case: PilotCase, has_pending: bool) -> dict:
    try:
        analysis = parse_intent_output(raw_output)
    except ValueError as exc:
        return {
            'raw_output': raw_output,
            'checks': dict.fromkeys(METRICS, False),
            'error': str(exc),
        }

    if not has_pending:
        analysis.continues_pending = False
    analysis_data = analysis.model_dump()
    if analysis.needs_clarification:
        route = 'clarify'
    elif is_reference_request({'intent_analysis': analysis_data}):
        route = 'explain'
    else:
        route = ROUTES.get(analysis.intent, 'agent')

    decision = {
        'intent': analysis.intent,
        'route': route,
        'needs_clarification': analysis.needs_clarification,
        'continues_pending': analysis.continues_pending,
    }
    checks = {name: value == getattr(case.expected, name) for name, value in decision.items()}
    checks['valid_intent_json'] = True
    return {
        'raw_output': raw_output,
        'analysis': analysis_data,
        'decision': decision,
        'checks': checks,
    }


def load_intent_model(
    model_dir: Path, adapter_dir: Path, *, load_in_4bit: bool = False,
) -> tuple[Any, Any, Any]:
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, GenerationConfig

    if not torch.cuda.is_available():
        raise RuntimeError('A CUDA-enabled PyTorch environment and NVIDIA GPU are required.')
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported(including_emulation=False) else torch.float16
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model_options = {'dtype': dtype, 'local_files_only': True}
    if load_in_4bit:
        from transformers import BitsAndBytesConfig

        model_options['quantization_config'] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type='nf4', bnb_4bit_compute_dtype=dtype,
        )
        model_options['device_map'] = {'': torch.cuda.current_device()}
    base_model = AutoModelForCausalLM.from_pretrained(model_dir, **model_options)
    model = PeftModel.from_pretrained(base_model, adapter_dir, local_files_only=True)
    if not load_in_4bit:
        model.to('cuda')
    model.eval()
    generation = GenerationConfig(
        do_sample=False,
        max_new_tokens=MAX_INTENT_OUTPUT_TOKENS,
        eos_token_id=base_model.generation_config.eos_token_id,
        pad_token_id=tokenizer.pad_token_id,
    )
    return model, tokenizer, generation


def tokenize_intent_prompt(model: Any, tokenizer: Any, messages: list[dict[str, str]]) -> Any:
    return tokenizer.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors='pt',
    ).to(model.device)


def generate_intent_output(
    model: Any, tokenizer: Any, generation: Any, inputs: Any, *,
    max_tokens: int = MAX_INTENT_OUTPUT_TOKENS,
) -> tuple[str, int, int]:
    import torch

    prompt_tokens = inputs['input_ids'].shape[-1]
    with torch.inference_mode():
        # Keep Transformers from replacing greedy decoding with Qwen's sampling defaults.
        output = model.generate(
            **inputs, generation_config=generation, use_model_defaults=False, max_new_tokens=max_tokens,
        )
    completion = output[0, prompt_tokens:]
    return tokenizer.decode(completion, skip_special_tokens=True), prompt_tokens, len(completion)


def evaluate(
    cases: list[PilotCase], model_dir: Path, adapter_dir: Path, *, load_in_4bit: bool = False,
) -> list[dict]:
    model, tokenizer, generation = load_intent_model(model_dir, adapter_dir, load_in_4bit=load_in_4bit)

    results = []
    for index, case in enumerate(cases, start=1):
        print(f'[{index}/{len(cases)}] {case.id}', flush=True)
        pending = pending_task(case.history)
        prompt = build_intent_prompt(case.user_input, case.history, pending)
        inputs = tokenize_intent_prompt(model, tokenizer, prompt)
        with model.disable_adapter():
            base_output, _, _ = generate_intent_output(model, tokenizer, generation, inputs)
        lora_output, _, _ = generate_intent_output(model, tokenizer, generation, inputs)

        results.append({
            'id': case.id,
            'category': case.category,
            'user_input': case.user_input,
            'pending_task': pending,
            'expected': case.expected.model_dump(),
            'base': score_output(base_output, case, pending is not None),
            'lora': score_output(lora_output, case, pending is not None),
        })
    return results


def summarize(results: list[dict], model: str) -> dict:
    counts = {
        metric: {'correct': sum(row[model]['checks'][metric] for row in results), 'total': len(results)}
        for metric in METRICS
    }
    pending = [row for row in results if row['pending_task'] is not None]
    counts['continues_pending_on_pending_cases'] = {
        'correct': sum(row[model]['checks']['continues_pending'] for row in pending),
        'total': len(pending),
    }
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', type=Path, help='Labeled pilot JSONL (default: intent_pilot.jsonl)')
    parser.add_argument('--model', type=Path, required=True, help='Local Qwen model directory')
    parser.add_argument('--adapter', type=Path, required=True, help='Local trained adapter directory')
    parser.add_argument('--output', type=Path, required=True, help='New JSON report file')
    parser.add_argument('--limit', type=int, help='Evaluate only the first N samples')
    parser.add_argument('--load-in-4bit', action='store_true', help='Load the base model in 4-bit NF4 (bitsandbytes)')
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')

    try:
        data_path = args.data
        if data_path is None:
            data_path = ROOT / 'intent_pilot.jsonl'
            if not data_path.is_file():
                data_path = ROOT / 'src/evals/datasets/intent_pilot.jsonl'

        if args.output.exists():
            raise ValueError(f'{args.output} already exists. Use a new report path.')
        if not args.output.parent.is_dir():
            raise ValueError(f'Report directory does not exist: {args.output.parent}')
        for directory in (args.model, args.adapter):
            if not directory.is_dir():
                raise ValueError(f'Local directory does not exist: {directory}')

        cases = load_cases(data_path)[:args.limit]
        results = evaluate(cases, args.model.resolve(), args.adapter.resolve(), load_in_4bit=args.load_in_4bit)
        summaries = {name: summarize(results, name) for name in ('base', 'lora')}
        report = {
            'dataset': str(data_path),
            'model': str(args.model),
            'adapter': str(args.adapter),
            'load_in_4bit': args.load_in_4bit,
            'summary': summaries,
            'cases': results,
        }
        serialized = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(serialized)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')

    for name, metrics in summaries.items():
        print(name)
        for metric, count in metrics.items():
            correct, total = count['correct'], count['total']
            result = f'{correct}/{total} ({correct / total:.1%})' if total else 'n/a'
            print(f'  {metric}: {result}')
    print(f'Report: {args.output}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
