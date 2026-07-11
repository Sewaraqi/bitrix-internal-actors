"""In-process client for internal_chat — the employee's read + write access.

internal_chat is now an in-process BitriX business system (a SQLite store, like the
Email System), so this client calls `chat_store` directly instead of over HTTP.
There is no token/auth step: the store authorizes by membership on the agent_id we
pass in. The employee still only ever touches chat through this client + the post
tool, so the "agents communicate through systems" boundary (KB §1.8, §8) holds.

Kept as a thin client (rather than calling chat_store everywhere) so perception
(reads) and the post tool (write) share one identity and one seam we can later swap
back to a remote transport without touching callers.
"""
from __future__ import annotations

from services.internal_chat import chat_store


class ChatError(RuntimeError):
    def __init__(self, status: int, text: str) -> None:
        super().__init__(f"internal_chat {status}: {text}")
        self.status = status


class InternalChatClient:
    def __init__(self, agent_id: str) -> None:
        self._agent_id = agent_id

    @property
    def agent_id(self) -> str:
        return self._agent_id

    def list_channels(self) -> list[dict]:
        return chat_store.list_channels(self._agent_id)

    def fetch_history(self, channel_id: str, since: str | None = None) -> list[dict]:
        """New messages in a channel. `since` is an opaque ISO cursor (a prior
        message's created_at); only messages with created_at > since are returned."""
        if not chat_store.is_member(channel_id, self._agent_id):
            raise ChatError(403, "not a member")
        return chat_store.get_messages(channel_id, since=since)

    def post_message(self, channel_id: str, body: str, source: str = "internal") -> dict:
        if not chat_store.is_member(channel_id, self._agent_id):
            raise ChatError(403, "not a member")
        message_id = chat_store.post(channel_id, self._agent_id, body, source)
        return chat_store.get_message(message_id)
