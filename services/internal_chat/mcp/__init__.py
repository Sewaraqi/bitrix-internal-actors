"""mcp_core adapter for Internal Chat.

The shared door: exposes the in-process `chat_store` as `mcp_core` tools so any
agent that speaks the shared tool contract (COO, CEO, ...) can post to and read
from the real chat without knowing anything about its SQLite backend.
"""
from services.internal_chat.mcp.chat_tools import (
    ReadChannelTool,
    SendChatMessageTool,
    build_chat_client,
    build_chat_registry,
    build_chat_tools,
)

__all__ = [
    "SendChatMessageTool",
    "ReadChannelTool",
    "build_chat_tools",
    "build_chat_registry",
    "build_chat_client",
]
