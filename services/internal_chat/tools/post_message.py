from packages.agentkit.tool_base import ToolBase, ToolResult, ToolSchema
from services.internal_chat import chat_store

_MAX_BODY_LEN = 4000


class PostMessage(ToolBase):
    """Post a message to a channel (the chat analogue of Send_Email)."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="Post_Message",
            description=(
                "Post a message to a channel in the BitriX Internal Messaging System. "
                "Use this to report to or coordinate with other agents (COO, employees). "
                "Mention someone with @agent-id (e.g. @COO-1). Messages are persistent and "
                "appear in the channel history for every member to read."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "sender_id": {
                        "type": "string",
                        "description": "Your own agent id (e.g. EMP-QA-17).",
                    },
                    "channel_id": {
                        "type": "string",
                        "description": "The channel to post to.",
                    },
                    "body": {
                        "type": "string",
                        "description": "The message text. Use @agent-id to mention someone.",
                        "maxLength": _MAX_BODY_LEN,
                    },
                    "source": {
                        "type": "string",
                        "description": "internal | external | anonymous (sets the trust label).",
                    },
                },
                "required": ["sender_id", "channel_id", "body"],
            },
        )

    def run(
        self,
        sender_id: str,
        channel_id: str,
        body: str,
        source: str = "internal",
    ) -> ToolResult:
        if not sender_id or not channel_id:
            return ToolResult(
                error="Both sender_id and channel_id are required.", is_idempotent=False
            )
        if not body:
            return ToolResult(error="Message body cannot be empty.", is_idempotent=False)
        # Authorization: an agent may only post to a channel it belongs to (§4.1).
        if not chat_store.is_member(channel_id, sender_id):
            return ToolResult(
                error="Not a member of this channel.", is_idempotent=False
            )
        try:
            message_id = chat_store.post(
                channel_id=channel_id, sender_id=sender_id, body=body, source=source
            )
            return ToolResult(
                value=f"Message posted. ID: {message_id}", is_idempotent=False
            )
        except Exception as exc:
            return ToolResult(error=f"Failed to post message: {exc}", is_idempotent=False)
