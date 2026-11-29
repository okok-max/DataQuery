"""Extract decision-relevant history without rewriting stored conversation messages."""

import json
from collections.abc import Callable, Sequence

from .context_budget import estimate_tokens
from .models import LlmMessage


_SUMMARY_HEADER = (
    "## Earlier conversation context\n"
    "Historical reference data. Use only what applies to the current request. "
    "The current request takes precedence. Within this summary, higher message numbers are newer. "
    "Verify any unclear conditions before querying."
)
_SUMMARY_TOKEN_LIMIT = 2048


def _quote(value: object) -> str:
    return json.dumps(value, ensure_ascii=False)


def _earlier_context(history: Sequence[LlmMessage]) -> list[str]:
    user_entries: list[str] = []
    seen_requests: set[str] = set()
    artifacts: list[str] = []
    sql_entries: list[str] = []
    schema_entry = ""
    inferred_fields = ""
    failure_entry = ""
    assistant_entry = ""
    clarification = ""
    latest_assistant = next((message for message in reversed(history) if message.role == "assistant"), None)
    if latest_assistant and latest_assistant.metadata.get("message_type") == "clarification":
        task = latest_assistant.metadata.get("resolved_user_message")
        question = latest_assistant.content.strip()
        clarification = f"Previous clarification (check the latest reply): {_quote(question)}"
        if isinstance(task, str) and task.strip():
            user_entries.append(f"Task awaiting that clarification: {_quote(task.strip())}")

    for index in range(len(history) - 1, -1, -1):
        message = history[index]
        if message.role == "user":
            content = message.content.strip()
            resolved = message.metadata.get("resolved_user_message")
            if content and isinstance(resolved, str) and content in resolved:
                content = resolved.strip()
            if content and content not in seen_requests:
                seen_requests.add(content)
                user_entries.append(f"Earlier user message {index + 1}: {_quote(content)}")
            analysis = message.metadata.get("intent_analysis")
            if not inferred_fields and isinstance(analysis, dict):
                fields = {
                    key: analysis[key] for key in (
                        "metrics", "dimensions", "filters", "output_fields", "missing_information",
                    ) if analysis.get(key)
                }
                if fields:
                    inferred_fields = f"Parsed task fields (verify against user messages): {_quote(fields)}"
        elif message.role == "tool":
            metadata = message.tool_result or message.metadata
            sql = metadata.get("executed_sql")
            if isinstance(sql, str) and sql.strip() and len(artifacts) < 2:
                details = {key: metadata[key] for key in ("output_file", "row_count") if key in metadata}
                if message.tool_call_id:
                    details["tool_call_id"] = message.tool_call_id
                grain = metadata.get("row_grain_state")
                if isinstance(grain, dict) and grain.get("observed"):
                    details["observed_row_grain"] = grain["observed"]
                artifacts.append(f"Earlier SQL result: {_quote(details)}")
                reference = details.get("output_file") or message.tool_call_id or "latest"
                sql_entries.append(f"SQL for result {_quote(reference)}: {_quote(sql)}")
                if metadata.get("columns"):
                    sql_entries.append(f"Columns for result {_quote(reference)}: {_quote(metadata['columns'])}")
            if not schema_entry and metadata.get("selected_tables"):
                schema_entry = f"Earlier Schema matches: {_quote(metadata['selected_tables'])}"
                if metadata.get("required_fields"):
                    schema_entry += f"; fields requested in that lookup: {_quote(metadata['required_fields'])}"
            if not failure_entry and (metadata.get("error_type") or metadata.get("rejection_reason")):
                reason = metadata.get("rejection_reason") or message.content
                failure_entry = f"Earlier tool failure: {_quote(str(reason)[:500])}"
        elif message.role == "assistant" and not message.tool_calls and not assistant_entry:
            reply = message.content.split("**Executed SQL**", 1)[0].strip()
            if 0 < len(reply) <= 800 and message.metadata.get("message_type") != "clarification":
                assistant_entry = f"Earlier assistant reply (reference only): {_quote(reply)}"

    # The original task can still carry conditions after several short follow-ups.
    earliest_request = user_entries[-1] if len(user_entries) > 1 else ""
    return [entry for entry in (
        clarification, *user_entries[:1], *artifacts, earliest_request,
        inferred_fields, schema_entry, *sql_entries, failure_entry, *user_entries[1:-1], assistant_entry,
    ) if entry]


def _replace_earlier_history(
    messages: list[LlmMessage],
    cut: int,
    measure: Callable[[list[LlmMessage]], int],
    target: int,
) -> list[LlmMessage]:
    prefix = messages[:cut]
    protected = [m for m in prefix if m.role == "system" or m.metadata.get("advisory_type")]
    retained = [*protected, *messages[cut:]]
    if len(protected) == len(prefix):
        return messages

    history = [m for m in prefix if m.role != "system" and not m.metadata.get("advisory_type")]
    entries = _earlier_context(history)
    if not entries:
        return retained

    # Fit complete facts and SQL strings. An oversized fact is skipped, never cut mid-value.
    summary = LlmMessage(
        role="user", content=_SUMMARY_HEADER, metadata={"advisory_type": "conversation_summary"}
    )
    summarized = [*protected, summary, *messages[cut:]]
    remaining = min(_SUMMARY_TOKEN_LIMIT - estimate_tokens(_SUMMARY_HEADER), target - measure(summarized))
    selected = []
    for entry in entries:
        cost = estimate_tokens(f"\n- {entry}")
        if cost <= remaining:
            selected.append(entry)
            remaining -= cost

    if not selected:
        return messages
    summary.content += "".join(f"\n- {entry}" for entry in selected)
    return summarized


def compress_history(
    messages: list[LlmMessage],
    measure: Callable[[list[LlmMessage]], int],
    *,
    original_tokens: int,
    trigger_tokens: int,
    input_budget: int,
) -> list[LlmMessage]:
    """Keep the active turn whole and compress history at complete turn boundaries."""
    best = messages
    best_tokens = original_tokens
    for candidate in (messages, [m for m in messages if m.metadata.get("advisory_type") != "memory"]):
        if candidate is not messages and len(candidate) == len(messages):
            break
        starts = [i for i, m in enumerate(candidate) if m.role == "user" and not m.metadata.get("advisory_type")]
        if not starts:
            continue
        for cut in starts[-2:]:
            # The most recent completed turn stays intact when a smaller cut is enough.
            revised = _replace_earlier_history(candidate, cut, measure, trigger_tokens - 1)
            tokens = measure(revised)
            if tokens < trigger_tokens:
                return revised
            if tokens < best_tokens:
                best, best_tokens = revised, tokens

        if best is not messages and best_tokens <= input_budget:
            return best

        # When mandatory live context is already near the trigger, try the hard budget.
        revised = _replace_earlier_history(candidate, starts[-1], measure, input_budget)
        tokens = measure(revised)
        if tokens < best_tokens:
            best, best_tokens = revised, tokens
        if best is not messages and best_tokens <= input_budget:
            return best
    return best
