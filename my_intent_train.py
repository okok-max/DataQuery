"""Train a LoRA adapter for DataQuery intent recognition on a CUDA server."""

from __future__ import annotations

import argparse
import json
from math import isfinite
from pathlib import Path


DEFAULT_MODEL = 'Qwen/Qwen2.5-1.5B-Instruct'


def load_samples(path: Path) -> list[dict]:
    records = []
    with path.open(encoding='utf-8-sig') as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                if not isinstance(record, dict):
                    raise ValueError('each sample must be an object')
                for field, roles in (('prompt', ('system', 'user')), ('completion', ('assistant',))):
                    messages = record.get(field)
                    if not isinstance(messages, list) or len(messages) != len(roles):
                        raise ValueError(f'{field} must contain {len(roles)} chat messages')
                    for message, role in zip(messages, roles):
                        if not isinstance(message, dict) or message.get('role') != role:
                            raise ValueError(f'{field} expected a {role} message')
                        if not isinstance(message.get('content'), str) or not message['content'].strip():
                            raise ValueError(f'{field} {role} content must contain text')
                if not isinstance(json.loads(record['completion'][0]['content']), dict):
                    raise ValueError('the assistant target must be a JSON object')
                records.append({'prompt': record['prompt'], 'completion': record['completion']})
            except ValueError as exc:
                raise ValueError(f'{path}:{line_number}: {exc}') from None
    if not records:
        raise ValueError(f'{path} contains no SFT samples')
    return records


def check_sequence_lengths(path: Path, records: list[dict], tokenizer, limit: int) -> None:
    for index, record in enumerate(records, start=1):
        tokens = tokenizer.apply_chat_template(
            record['prompt'] + record['completion'], tokenize=True, return_dict=False,
        )
        if len(tokens) > limit:
            raise ValueError(
                f'{path} sample {index} has {len(tokens)} tokens and exceeds --max-length {limit}'
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train', required=True, type=Path, help='Converted SFT training JSONL')
    parser.add_argument('--eval', type=Path, help='Converted development JSONL, disjoint from training')
    parser.add_argument('--output', required=True, type=Path, help='Adapter and checkpoint directory')
    parser.add_argument('--model', default=DEFAULT_MODEL, help='Qwen-compatible model ID or local path')
    parser.add_argument('--max-length', type=int, default=4096)
    parser.add_argument('--epochs', type=float, default=2.0)
    parser.add_argument('--max-steps', type=int, help='Optional step limit for a smoke run')
    parser.add_argument('--resume-from-checkpoint', type=Path)
    args = parser.parse_args()
    if (
        args.max_length < 1 or not isfinite(args.epochs) or args.epochs <= 0
        or (args.max_steps is not None and args.max_steps < 1)
    ):
        parser.error('max length, epochs and any step limit must be positive')

    try:
        if args.resume_from_checkpoint is not None:
            checkpoint = args.resume_from_checkpoint.resolve()
            if checkpoint.parent != args.output.resolve() or not (checkpoint / 'trainer_state.json').is_file():
                raise ValueError('resume requires a Trainer checkpoint inside the output directory')
        elif args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
            raise ValueError('use a new or empty output directory, or resume from an existing checkpoint')
        training = load_samples(args.train)
        evaluation = load_samples(args.eval) if args.eval else None
        if evaluation is not None:
            train_prompts = {json.dumps(row['prompt'], sort_keys=True) for row in training}
            if any(json.dumps(row['prompt'], sort_keys=True) in train_prompts for row in evaluation):
                raise ValueError('training and evaluation contain an identical prompt')
    except (OSError, ValueError) as exc:
        parser.exit(1, f'{exc}\n')

    try:
        import torch
        from datasets import Dataset
        from peft import LoraConfig
        from transformers import AutoTokenizer
        from trl import SFTConfig, SFTTrainer
    except ImportError as exc:
        parser.exit(1, f'Missing GPU training dependencies ({exc}). See the remote training guide.\n')
    if not torch.cuda.is_available():
        parser.exit(1, 'A CUDA-enabled PyTorch environment and NVIDIA GPU are required.\n')

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    try:
        check_sequence_lengths(args.train, training, tokenizer, args.max_length)
        if evaluation is not None:
            check_sequence_lengths(args.eval, evaluation, tokenizer, args.max_length)
    except ValueError as exc:
        parser.exit(1, f'{exc}\n')

    bf16 = torch.cuda.is_bf16_supported(including_emulation=False)
    config = SFTConfig(
        output_dir=str(args.output),
        max_length=args.max_length,
        num_train_epochs=args.epochs,
        max_steps=args.max_steps if args.max_steps is not None else -1,
        per_device_train_batch_size=1,
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=8,
        gradient_checkpointing=True,
        gradient_checkpointing_kwargs={'use_reentrant': False},
        learning_rate=1e-4,
        model_init_kwargs={'torch_dtype': torch.bfloat16 if bf16 else torch.float16},
        bf16=bf16,
        fp16=not bf16,
        completion_only_loss=True,
        eval_strategy='epoch' if evaluation is not None else 'no',
        save_strategy='epoch',
        save_total_limit=2,
        load_best_model_at_end=evaluation is not None,
        logging_steps=1,
        report_to='none',
    )
    adapter = LoraConfig(
        r=8, lora_alpha=16, lora_dropout=0.05,
        target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj'], task_type='CAUSAL_LM',
    )
    trainer = SFTTrainer(
        model=args.model, args=config, processing_class=tokenizer, peft_config=adapter,
        train_dataset=Dataset.from_list(training),
        eval_dataset=Dataset.from_list(evaluation) if evaluation is not None else None,
    )
    trainer.train(
        resume_from_checkpoint=str(args.resume_from_checkpoint) if args.resume_from_checkpoint else None,
    )
    trainer.save_model(str(args.output))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
