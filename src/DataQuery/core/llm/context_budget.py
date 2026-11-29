"""Preflight token budget for text requests."""

import json
import re
from dataclasses import dataclass
from math import ceil
from typing import Any, Optional


_NON_ASCII = re.compile(r"[^\x00-\x7f]")


def estimate_tokens(value: Any) -> int:
    """Estimate tokens for serialized model input or an individual fragment."""
    serialized = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    non_ascii_count = sum(1 for _ in _NON_ASCII.finditer(serialized))
    # DeepSeek's published estimates are 0.3 tokens per English character
    # and 0.6 per Chinese character. This also estimates serialized framing.
    return ceil(0.3 * (len(serialized) + non_ascii_count))


@dataclass(frozen=True)
class ContextBudget:
    context_window_tokens: int
    reserved_output_tokens: int
    trigger_ratio: float = 0.9

    def __post_init__(self) -> None:
        if not 0 < self.reserved_output_tokens < self.context_window_tokens:
            raise ValueError("Reserved output tokens must be positive and smaller than the context window")
        if not 0 < self.trigger_ratio <= 1:
            raise ValueError("The context budget trigger ratio must be greater than 0 and at most 1")

    def assess(
        self, model_input: dict[str, Any], *, max_output_tokens: Optional[int] = None
    ) -> dict[str, int | bool]:
        """Estimate input tokens and report whether the request is close to its limit."""
        estimated_input_tokens = estimate_tokens(model_input)
        output_tokens = (
            self.reserved_output_tokens if max_output_tokens is None else max_output_tokens
        )
        input_budget = max(0, self.context_window_tokens - output_tokens)
        trigger_tokens = ceil(input_budget * self.trigger_ratio)
        return {
            "estimated_input_tokens": estimated_input_tokens,
            "input_budget_tokens": input_budget,
            "reserved_output_tokens": output_tokens,
            "trigger_input_tokens": trigger_tokens,
            "triggered": estimated_input_tokens >= trigger_tokens,
            "over_budget": estimated_input_tokens > input_budget,
        }
