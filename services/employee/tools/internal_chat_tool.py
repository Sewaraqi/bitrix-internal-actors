"""Tool: post a message to an internal_chat channel as this employee.

This is the employee's primary way of acting on the world — and, for the QA
persona, the crisis trigger: posting the suspicious result to the incident
channel is what emits MESSAGE_POSTED and activates the COO/CEO.

Posting is a WRITE with side effects, so `is_idempotent=False` — the executor
runs it exactly once and never blind-retries a POST that may have succeeded.
The HTTP + auth live in `InternalChatClient`; this class only adapts it to the
tool interface the ReAct loop calls.
"""
from __future__ import annotations

from packages.agentkit.tool_base import ToolBase, ToolResult, ToolSchema

from services.employee.tools.internal_chat_client import InternalChatClient


class InternalChatPostTool(ToolBase):
    def __init__(self, client: InternalChatClient) -> None:
        self._client = client

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="post_message",
            description=(
                "Post a message to a chat channel you are a member of. Use this to "
                "report an issue, escalate a concern, or reply to colleagues."
            ),
            parameters={
                "type": "object",
                "required": ["channel_id", "body"],
                "properties": {
                    "channel_id": {"type": "string",
                                   "description": "the channel to post in, e.g. CH-12"},
                    "body": {"type": "string", "description": "the message text"},
                    "source": {"type": "string", "enum": ["internal", "external", "anonymous"],
                               "description": "message source label (default internal)"},
                },
            },
        )

    def run(self, channel_id: str, body: str, source: str = "internal") -> ToolResult:
        try:
            msg = self._client.post_message(channel_id, body, source)
        except Exception as exc:  # noqa: BLE001 — surface any failure as a tool error
            return ToolResult(error=str(exc), is_idempotent=False)
        return ToolResult(value=msg, is_idempotent=False)
