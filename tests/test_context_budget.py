from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from DataQuery.core.errors import LlmServiceError
from DataQuery.core.llm import LlmMessage, LlmRequest
from DataQuery.core.llm.context_budget import ContextBudget
from DataQuery.core.tool import ToolCall, ToolSchema
from DataQuery.core.user import User
from DataQuery.integrations.llmservice.openai import OpenAILlmService


class ContextBudgetTests(unittest.IsolatedAsyncioTestCase):
    def test_trigger_and_over_budget_with_request_output_override(self):
        budget = ContextBudget(context_window_tokens=10, reserved_output_tokens=2, trigger_ratio=0.8)
        model_input = {"messages": []}

        within = budget.assess(model_input)
        self.assertEqual(within["estimated_input_tokens"], 5)
        self.assertEqual(within["input_budget_tokens"], 8)
        self.assertFalse(within["triggered"])

        near = budget.assess(model_input, max_output_tokens=4)
        self.assertEqual(near["trigger_input_tokens"], 5)
        self.assertTrue(near["triggered"])
        self.assertFalse(near["over_budget"])

        over = budget.assess(model_input, max_output_tokens=6)
        self.assertTrue(over["triggered"])
        self.assertTrue(over["over_budget"])

    async def test_streaming_and_non_streaming_measure_the_prompt_payload(self):
        budget = ContextBudget(context_window_tokens=430, reserved_output_tokens=40)
        user = User(id="user-1", username="tester", email="tester@example.com")
        request = LlmRequest(
            user=user,
            system_prompt="Use the database schema.",
            messages=[
                LlmMessage(role="user", content="Show sales by region."),
                LlmMessage(
                    role="assistant",
                    content="",
                    tool_calls=[ToolCall(id="call-1", name="lookup", arguments={"table": "sales"})],
                ),
                LlmMessage(role="tool", content="Tool result. " * 20, tool_call_id="call-1"),
                LlmMessage(role="user", content="Retrieved business rule. " * 20,
                           metadata={"advisory_type": "business_knowledge"}),
            ],
            tools=[ToolSchema(name="lookup", description="Look up a table", parameters={})],
            metadata={"internal_only": "x" * 1000},
        )
        client = Mock()
        create = client.chat.completions.create
        create.side_effect = [SimpleNamespace(choices=[]), iter([])]
        with patch("openai.OpenAI", return_value=client):
            service = OpenAILlmService(model="deepseek-v4-flash", context_budget=budget)

        with self.assertLogs("DataQuery.integrations.llmservice.openai.llm", level="WARNING") as logs:
            await service.send_request(request)
            summary = request.metadata["context_budget"]
            streaming_request = request.model_copy(update={"stream": True}, deep=True)
            async for _ in service.stream_request(streaming_request):
                pass

        self.assertEqual(len(logs.records), 2)
        self.assertTrue(summary["triggered"])
        self.assertEqual(streaming_request.metadata["context_budget"], summary)
        for call in create.call_args_list:
            payload = call.kwargs
            model_input = {"messages": payload["messages"], "tools": payload["tools"]}
            measurement = budget.assess(model_input)
            self.assertEqual(summary["final_estimated_input_tokens"], measurement["estimated_input_tokens"])
            self.assertFalse(summary["compressed"])
            self.assertNotIn("metadata", payload)
            self.assertNotIn("max_tokens", payload)

    async def test_compression_keeps_user_conditions_sql_and_live_tool_group(self):
        budget = ContextBudget(context_window_tokens=900, reserved_output_tokens=100)
        user = User(id="user-1")
        conditions = "净销售额，按订单日期和地区汇总，排除取消订单。"
        sql = "SELECT region, SUM(net_sales) FROM sales.orders GROUP BY region"
        old_calls = [ToolCall(id="old-sql", name="run_sql", arguments={"sql": sql})]
        active_calls = [
            ToolCall(id="current-1", name="lookup", arguments={"field": "order_date"}),
            ToolCall(id="current-2", name="lookup", arguments={"field": "status"}),
        ]
        old_result = LlmMessage(
            role="tool", content="Bulky archived query result. " * 1000, tool_call_id="old-sql",
            tool_result={"executed_sql": sql, "output_file": "query_results_old.csv",
                         "row_count": 5, "columns": ["region", "net_sales"]},
        )
        request = LlmRequest(user=user, system_prompt="Follow SQL policy.", messages=[
            LlmMessage(role="user", content=conditions,
                       metadata={"intent_analysis": {"metrics": ["净销售额"]}}),
            LlmMessage(role="assistant", content="", tool_calls=old_calls),
            old_result,
            LlmMessage(role="assistant", content="Previous result ready."),
            LlmMessage(role="user", content="画柱状图。"),
            LlmMessage(role="assistant", content="每个地区都要画吗？",
                       metadata={"message_type": "clarification", "resolved_user_message": "画柱状图。"}),
            LlmMessage(role="user", content="都要，改成去年。"),
            LlmMessage(role="assistant", content="", tool_calls=active_calls),
            LlmMessage(role="tool", content="Order date result", tool_call_id="current-1"),
            LlmMessage(role="tool", content="Status result", tool_call_id="current-2"),
            LlmMessage(role="user", content="Use reviewed metric v2.",
                       metadata={"advisory_type": "business_knowledge"}),
            LlmMessage(role="user", content="Current Schema lock notice.",
                       metadata={"advisory_type": "runtime_context_notice"}),
        ])
        client = Mock()
        create = client.chat.completions.create
        create.side_effect = [SimpleNamespace(choices=[]), iter([])]
        with patch("openai.OpenAI", return_value=client):
            service = OpenAILlmService(model="deepseek-v4-flash", context_budget=budget)

        original = [message.model_dump() for message in request.messages]
        await service.send_request(request)
        async for _ in service.stream_request(request):
            pass

        self.assertEqual([message.model_dump() for message in request.messages], original)
        self.assertTrue(request.metadata["context_budget"]["compressed"])
        self.assertLess(request.metadata["context_budget"]["final_estimated_input_tokens"], 720)
        first, second = (call.kwargs["messages"] for call in create.call_args_list)
        self.assertEqual(first, second)
        summary = next(message["content"] for message in first if "Earlier conversation context" in message["content"])
        for fact in (conditions, "query_results_old.csv", sql):
            self.assertIn(fact, summary)
        self.assertTrue(any(message["content"] == "每个地区都要画吗？" for message in first))
        self.assertTrue(any(message["content"] == "都要，改成去年。" for message in first))
        self.assertTrue(any(message["content"] == "Use reviewed metric v2." for message in first))
        self.assertTrue(any(message["content"] == "Current Schema lock notice." for message in first))
        self.assertEqual([message["tool_call_id"] for message in first if message["role"] == "tool"],
                         ["current-1", "current-2"])
        self.assertEqual([call["id"] for message in first for call in message.get("tool_calls", [])],
                         ["current-1", "current-2"])

    async def test_oversized_active_turn_fails_before_calling_provider(self):
        budget = ContextBudget(context_window_tokens=100, reserved_output_tokens=25)
        request = LlmRequest(user=User(id="user-1"), messages=[
            LlmMessage(role="user", content="Current question. " * 100),
        ])
        client = Mock()
        with patch("openai.OpenAI", return_value=client):
            service = OpenAILlmService(model="deepseek-v4-flash", context_budget=budget)

        with self.assertRaisesRegex(LlmServiceError, "Required context exceeds"):
            await service.send_request(request)
        client.chat.completions.create.assert_not_called()
        self.assertTrue(request.metadata["context_budget"]["final_over_budget"])

    async def test_clarification_survives_archiving_the_latest_completed_turn(self):
        request = LlmRequest(user=User(id="user-1"), messages=[
            LlmMessage(role="user", content="Report annual sales by territory."),
            LlmMessage(role="assistant", content="Archived context. " * 600),
            LlmMessage(role="assistant", content="Gross or net sales?", metadata={
                "message_type": "clarification",
                "resolved_user_message": "Report annual sales by territory.",
            }),
            LlmMessage(role="user", content="Net sales, please."),
        ])
        client = Mock()
        client.chat.completions.create.return_value = SimpleNamespace(choices=[])
        with patch("openai.OpenAI", return_value=client):
            service = OpenAILlmService(
                model="deepseek-v4-flash",
                context_budget=ContextBudget(context_window_tokens=500, reserved_output_tokens=40),
            )

        await service.send_request(request)

        summary, current = client.chat.completions.create.call_args.kwargs["messages"]
        self.assertIn("Gross or net sales?", summary["content"])
        self.assertIn("Report annual sales by territory.", summary["content"])
        self.assertEqual(current["content"], "Net sales, please.")
