"""
Schema retrieve context enricher for injecting expand mode context.

This enricher retrieves conversation history from ConversationStore and
injects seed_tables into the ToolContext for expand mode retrieval.
"""

import logging
from typing import TYPE_CHECKING, Optional

from ..storage import ConversationStore
from .base import ToolContextEnricher

if TYPE_CHECKING:
    from ...core.tool.models import ToolContext

logger = logging.getLogger(__name__)


class SchemaRetrieveContextEnricher(ToolContextEnricher):
    """Enricher for injecting expand mode context into ToolContext.

    This enricher:
    1. Prefers turn-local schema snapshot already present in context metadata
    2. Falls back to ConversationStore history when needed
    3. Identifies previous SchemaRetrieveTool call results
    4. Extracts seed_tables from metadata
    5. Injects expand context into context.metadata

    The LLM can then use this context to decide whether to use expand mode.

    Example:
        >>> enricher = SchemaRetrieveContextEnricher(conversation_store)
        >>> enriched_context = await enricher.enrich_context(context)
    """

    def __init__(
        self,
        conversation_store: Optional[ConversationStore] = None,
        tool_name: str = "schema_retrieve"
    ):
        """Initialize the enricher.

        Args:
            conversation_store: Optional conversation storage for retrieving history.
                               If not provided, enricher will skip injection.
            tool_name: Name of the schema retrieve tool to track (default: "schema_retrieve")
        """
        self._conversation_store = conversation_store
        self._tool_name = tool_name
#从上下文元数据的几个可能位置，找出已有的 Schema 检索摘要；必要时，把扩展检索上下文转换成统一的摘要格式。
    def _extract_explicit_schema_summary(self, metadata: dict) -> Optional[dict]:
        summary = metadata.get("last_schema_summary")
        if isinstance(summary, dict) and summary:
            return summary

        governance = metadata.get("schema_governance")
        if isinstance(governance, dict):
            summary = governance.get("last_schema_summary")
            if isinstance(summary, dict) and summary:
                return summary

        schema_context = metadata.get("schema_retrieve_context")
        if isinstance(schema_context, dict) and schema_context:
            selected_tables = list(schema_context.get("seed_tables", []) or [])
            selected_table_refs = list(
                schema_context.get("seed_table_refs", []) or []
            )
            if (
                selected_tables
                or selected_table_refs
                or schema_context.get("summary_text")
                or schema_context.get("last_query")
            ):#有表名，或有表引用，或有摘要文字，或有上次查询
                return {
                    "tool_name": self._tool_name,
                    "query": schema_context.get("last_query", ""),
                    "search_mode": schema_context.get(
                        "last_search_mode",
                        schema_context.get("search_mode", "unknown"),
                    ),
                    "graph_hint": schema_context.get("graph_hint", "none"),
                    "required_fields": schema_context.get("required_fields", []),
                    "domain_filter": schema_context.get("domain_filter"),
                    "selected_tables": selected_tables,
                    "selected_table_refs": selected_table_refs,
                    "summary_text": schema_context.get("summary_text"),
                    "schema_locked": schema_context.get("schema_locked", False),
                    "lock_reason": schema_context.get("lock_reason"),
                    "success": bool(selected_tables),
                    "total_results": len(selected_tables),
                }

        return None

    def _write_schema_context(#把已经找到的 Schema 摘要写入工具上下文，让后续检索能够利用之前发现的表和查询条件
        self,
        context: "ToolContext",
        summary: dict,
    ) -> None:
        selected_tables = list(summary.get("selected_tables", []) or [])#从摘要中取出信息
        selected_table_refs = list(summary.get("selected_table_refs", []) or [])
        previous_query = summary.get("query", "")
        graph_hint = summary.get("graph_hint", "none")
        required_fields = summary.get("required_fields", [])
        domain_filter = summary.get("domain_filter")
        lock_reason = summary.get("lock_reason")
        context.metadata["last_schema_summary"] = dict(summary)

        if selected_tables:
            logger.info(
                "Injecting expand context with %s seed tables", len(selected_tables)
            )
            context.metadata["schema_retrieve_context"] = {
                "seed_tables": selected_tables,
                "seed_table_refs": selected_table_refs,
                "expand_mode": True,
                "last_query": previous_query,
                "graph_hint": graph_hint,
                "required_fields": required_fields,
                "domain_filter": domain_filter,
                "summary_text": summary.get("summary_text"),
                "schema_locked": summary.get("schema_locked", False),
                "lock_reason": lock_reason,
            }
        else:
            context.metadata["schema_retrieve_context"] = {
                "seed_tables": [],
                "seed_table_refs": [],
                "expand_mode": False,
                "last_query": previous_query,
                "last_search_mode": summary.get("search_mode"),
                "graph_hint": graph_hint,
                "required_fields": required_fields,
                "domain_filter": domain_filter,
                "summary_text": summary.get("summary_text"),
                "schema_locked": summary.get("schema_locked", False),
                "lock_reason": lock_reason,
            }
#优先利用当前上下文中的 Schema 摘要；没有时，再从最近的聊天记录恢复检索信息，写入工具上下文。
    async def enrich_context(self, context: "ToolContext") -> "ToolContext":
        """Enrich the tool context with schema retrieve expand context.

        Args:
            context: The tool context to enrich

        Returns:
            Enriched context with schema_retrieve_context in metadata
        """
        if not self._conversation_store:
            logger.debug("No conversation store configured, skipping enrich")
            return context

        try:
            # Prefer the turn-local snapshot first; only fall back to history if
            # the current context does not already carry schema retrieval state.
            explicit_summary = self._extract_explicit_schema_summary(context.metadata or {})
            if explicit_summary:
                self._write_schema_context(context, explicit_summary)#找到后，写入统一的 Schema 上下文格式，然后直接返回，不再读取历史。
                return context

            if context.topic_id:
                conversation = await self._conversation_store.get_conversation(
                    context.conversation_id, context.user
                )
                history = conversation.topic_messages(context.topic_id)[-10:] if conversation else []
            else:
                history = await self._conversation_store.get_recent(
                    conversation_id=context.conversation_id, limit=10,
                )

            if not history:
                logger.debug("No conversation history found")
                return context

            # Find the last SchemaRetrieveTool call result
            last_schema_result = None#找到的检索摘要或结果。
            saw_schema_retrieve_signal = False#是否看到调用过检索工具的线索
            for msg in reversed(history):#首先查看消息自身的元数据：
                metadata = {}
                if hasattr(msg, "metadata") and msg.metadata:
                    metadata = msg.metadata or {}
                    explicit_summary = self._extract_explicit_schema_summary(metadata)
                    if explicit_summary:
                        last_schema_result = explicit_summary
                        break

                # Check if this is a tool result message#如果消息带有工具结果，根据其类型取数据：
                if hasattr(msg, 'tool_result') and msg.tool_result:
                    metadata = (
                        msg.tool_result
                        if isinstance(msg.tool_result, dict)#工具结果是字典：直接使用。
                        else getattr(msg.tool_result, "metadata", {}) or {}#工具结果是对象：取其 metadata 属性。
                    )
                    if not metadata and hasattr(msg, "metadata"):#工具结果没有 metadata：再看消息自身的 metadata。
                        metadata = msg.metadata or {}#
                    explicit_summary = self._extract_explicit_schema_summary(metadata)#
                    if explicit_summary:
                        last_schema_result = explicit_summary
                        break
                    if metadata.get("tool_name") == self._tool_name:#然后优先提取显式摘要；没有摘要时，检查工具名称：
                        last_schema_result = metadata
                        saw_schema_retrieve_signal = True
                        break
                # Also check for tool_calls in assistant messages
                elif hasattr(msg, 'tool_calls') and msg.tool_calls:#这个 elif 表示：没有进入上面的工具结果分支时，再检查调用记录
                    for tc in msg.tool_calls:
                        tc_name = getattr(tc, "name", None)
                        if tc_name is None and isinstance(tc, dict):
                            tc_name = tc.get("name")#同时兼容对象和字典形式。

                        if tc_name == self._tool_name:
                            saw_schema_retrieve_signal = True
                            # Found a schema_retrieve call, check if we have results
                            # from subsequent messages
                            pass

            if not last_schema_result:#根据是否找到结果完成处理没找到结果就返回。调用线索只用于帮助输出日志
                if saw_schema_retrieve_signal:
                    logger.debug(
                        "No previous schema_retrieve result found in history"
                    )
                return context

            self._write_schema_context(context, last_schema_result)

        except Exception as e:
            logger.warning(f"Failed to enrich context with schema retrieve data: {e}")

        return context
