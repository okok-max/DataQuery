"""
Storage domain models.

This module contains data models for conversation storage.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from ..tool.models import ToolCall
from ..user.models import User


DEFAULT_TOPIC_ID = "default"
TOPIC_NAVIGATION = "topic_navigation"


class Message(BaseModel):
    """Single message in a conversation."""

    role: str = Field(description="Message role (user/assistant/system/tool)")
    content: str = Field(description="Message content")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: Dict[str, Any] = Field(default_factory=dict)
    topic_id: Optional[str] = None
    tool_result: Optional[Dict[str, Any]] = Field(default=None)
    tool_calls: Optional[List[ToolCall]] = Field(default=None)
    tool_call_id: Optional[str] = Field(
        default=None, description="ID if this is a tool response"
    )


class Conversation(BaseModel):
    """Conversation containing multiple messages."""

    id: str = Field(description="Unique conversation identifier")
    user: User = Field(description="User this conversation belongs to")
    messages: List[Message] = Field(
        default_factory=list, description="Messages in conversation"
    )
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    active_topic_id: Optional[str] = Field(
        default=None, description="Selected topic after the first switch",
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict, description="Additional conversation metadata"
    )

    def add_message(self, message: Message) -> None:
        """Add a message to the conversation."""
        if self.active_topic_id is not None:
            message = message.model_copy(update={"topic_id": self.active_topic_id})
        self.messages.append(message)
        self.updated_at = datetime.now(timezone.utc)

    def topic_messages(self, topic_id: Optional[str] = None) -> List[Message]:
        """Read the selected topic, including untagged history in the default topic."""
        selected = topic_id or self.active_topic_id or DEFAULT_TOPIC_ID
        return [
            message for message in self.messages
            if (message.topic_id or DEFAULT_TOPIC_ID) == selected
            and message.metadata.get("message_type") != TOPIC_NAVIGATION
        ]
