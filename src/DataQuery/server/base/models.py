"""
Request and response models for DataQuery server endpoints.
"""

import time
import uuid
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):#前端调用聊天接口时，请求数据应是什么格式
    """Request model for chat endpoints."""

    message: str = Field(description="User message")
    conversation_id: Optional[str] = Field(default=None, description="Conversation ID")
    request_id: Optional[str] = Field(
        default=None, description="Request ID for tracing"
    )
    metadata: Dict[str, Any] = Field(
        default_factory=dict, description="Additional metadata"
    )

#表示 聊天流式响应中的一条消息包。它把 Agent 产生的 UI 组件转换成字典，再附上会话 ID、请求 ID 和时间，方便发送给前端。
class ChatStreamChunk(BaseModel):
    """Single chunk in a streaming chat response."""

    rich: Dict[str, Any] = Field(description="Rich component data for advanced UIs")#富组件数据，例如文字、表格、状态栏更新
    simple: Optional[Dict[str, Any]] = Field(#简化组件数据，当前输出中省略
        default=None,
        description="Simple component data for basic UIs",
        exclude=True,#这个字段可以存在于 Python 对象中，但通过 model_dump()、model_dump_json() 输出时会被排除。
    )

    # Stream metadata
    conversation_id: str = Field(description="Conversation ID")
    request_id: str = Field(description="Request ID")
    timestamp: float = Field(default_factory=time.time, description="Timestamp")

    @classmethod
    def from_component(
        cls,
        component: Any,
        conversation_id: str,
        request_id: str,
    ) -> "ChatStreamChunk":
        """Create chunk from UI component or rich component.
        
        Handles UiComponent specially by extracting the nested rich_component
        and serializing it correctly for the frontend.
        """
        #兼容不同形式的组件输入，统一转换成 rich_data 字典，供后续包装和发送
        # Special handling for UiComponent - it wraps rich_component and simple_component
        # We need to extract and serialize the nested components correctly
        if hasattr(component, 'rich_component') and hasattr(component, 'simple_component'):
            # This is UiComponent - extract and serialize the nested components
            rich_comp = component.rich_component
            
            # Serialize the rich component
            if hasattr(rich_comp, 'serialize_for_frontend'):#有 serialize_for_frontend() → 调用专门的前端序列化方法
                rich_data = rich_comp.serialize_for_frontend()
            elif hasattr(rich_comp, 'model_dump'):#有 model_dump() → 调用 Pydantic 的 model_dump() 方法
                rich_data = rich_comp.model_dump()
            else:
                rich_data = rich_comp if isinstance(rich_comp, dict) else {'data': str(rich_comp)}#否则本身是字典 → 直接使用，如果不是字典就包装成 {'data': str(rich_comp)} 形式的字典
            # The current webcomponent chat UI renders the rich component directly.
            # Keeping the legacy simple payload in the stream can produce duplicate
            # fallback cards (often labeled "INFO"), so omit it here.
            simple_data = None
        elif hasattr(component, 'serialize_for_frontend'):#前面的 UiComponent 包装判断没有命中时，怎样转换直接传入的组件或数据。
            # Has serialization method (e.g., RichComponent)
            rich_data = component.serialize_for_frontend()
            simple_data = None
        elif hasattr(component, 'model_dump'):# Pydantic model without serialize_for_frontend
            # Pydantic model without serialize_for_frontend
            rich_data = component.model_dump()
            simple_data = None
        else:
            # Raw dict or object
            rich_data = component if isinstance(component, dict) else {'data': str(component)}
            simple_data = None

        return cls(#用刚才整理好的数据创建一个 ChatStreamChunk 对象，并返回。
            rich=rich_data,
            simple=simple_data,
            conversation_id=conversation_id,
            request_id=request_id,
        )

    @classmethod
    def from_dict(
        cls,
        data: Dict[str, Any],
        conversation_id: str,
        request_id: str,
    ) -> "ChatStreamChunk":
        """Create chunk from dictionary data."""
        return cls(
            rich=data.get('rich', data),
            simple=None,
            conversation_id=conversation_id,
            request_id=request_id,
        )


class ChatResponse(BaseModel):#ChatResponse 用来把多条 ChatStreamChunk 汇总成一次完整响应，供非流式聊天接口返回。
    """Complete chat response for polling endpoints."""

    chunks: List[ChatStreamChunk] = Field(description="Response chunks")
    conversation_id: str = Field(description="Conversation ID")
    request_id: str = Field(description="Request ID")
    total_chunks: int = Field(description="Total number of chunks")

    @classmethod
    def from_chunks(cls, chunks: List[ChatStreamChunk]) -> "ChatResponse":
        """Create response from chunks."""
        if not chunks:
            return cls(chunks=[], conversation_id="", request_id="", total_chunks=0)

        return cls(
            chunks=chunks,
            conversation_id=chunks[0].conversation_id,
            request_id=chunks[0].request_id,
            total_chunks=len(chunks),
        )
