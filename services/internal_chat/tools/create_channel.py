from packages.agentkit.tool_base import ToolBase, ToolResult, ToolSchema
from services.internal_chat import chat_store

_TYPES = {"direct", "group", "announcement", "incident"}


class CreateChannel(ToolBase):
    """Open an internal-chat channel (a room agents coordinate through)."""

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name="Create_Channel",
            description=(
                "Open a channel in the BitriX Internal Messaging System so agents can "
                "coordinate. Use 'incident' for crisis coordination, 'group' for a normal "
                "room, 'direct' for a 1:1, 'announcement' for a broadcast. You are added "
                "as the channel owner; list the other agent ids to add as members."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "creator": {
                        "type": "string",
                        "description": "Your own agent id (e.g. COO-1).",
                    },
                    "type": {
                        "type": "string",
                        "description": "Channel type: direct | group | announcement | incident.",
                    },
                    "name": {
                        "type": "string",
                        "description": "A short name for the channel (e.g. ht-crisis).",
                    },
                    "members": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Agent ids to add as members (besides yourself).",
                    },
                    "correlation_id": {
                        "type": "string",
                        "description": "Optional incident id tying this channel to a crisis.",
                    },
                },
                "required": ["creator", "type", "members"],
            },
        )

    def run(
        self,
        creator: str,
        type: str,
        members: list[str],
        name: str | None = None,
        correlation_id: str | None = None,
    ) -> ToolResult:
        if not creator:
            return ToolResult(error="creator is required.", is_idempotent=False)
        if type not in _TYPES:
            return ToolResult(
                error=f"type must be one of {sorted(_TYPES)}.", is_idempotent=False
            )
        members = members or []
        if type == "direct":
            unique = {creator, *members}
            if len(unique) != 2:
                return ToolResult(
                    error="direct channels require exactly 2 distinct members.",
                    is_idempotent=False,
                )
        try:
            channel_id = chat_store.create_channel(
                channel_type=type,
                name=name,
                members=members,
                creator=creator,
                correlation_id=correlation_id,
            )
            return ToolResult(
                value=f"Channel created. ID: {channel_id}", is_idempotent=False
            )
        except Exception as exc:
            return ToolResult(error=f"Failed to create channel: {exc}", is_idempotent=False)
