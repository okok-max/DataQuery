"""
DataQuery Server - FastAPI server implementation for DataQuery Agents.

This module provides the FastAPI server factory for serving
DataQuery agents over HTTP with SSE, WebSocket, and polling endpoints.

Example:
    >>> from DataQuery.core.agent import Agent
    >>> from DataQuery.server.fastapi import DataQueryFastAPIServer
    >>> 
    >>> server = DataQueryFastAPIServer(agent)
    >>> server.run()
"""

from .base import ChatRequest, ChatStreamChunk, ChatResponse, ChatHandler
from .fastapi import DataQueryFastAPIServer

__all__ = [
    "ChatHandler",
    "ChatRequest", 
    "ChatStreamChunk",
    "ChatResponse",
    "DataQueryFastAPIServer",
]
