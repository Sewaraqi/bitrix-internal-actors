"""Open the coordination rooms a crisis needs.

A crisis is coordinated in an `incident` channel, and an agent can only read or
post where it is a member (KB §4.1). So *something* must open that room and seat
the right agents before anyone can talk. That is a coordination concern, not an
agent decision — it lives here, next to the activation logic, and is triggered by
a crisis-start (a scenario `submit` today, a `CRISIS_STARTED` event later).

Thin on purpose: it wraps `chat_store.create_channel` with the incident defaults
so there is one obvious entry point and the COO is never accidentally left out.
"""
from __future__ import annotations

from services.internal_chat import chat_store


def open_incident_channel(
    correlation_id: str,
    members: list[str],
    *,
    name: str | None = None,
    creator: str = "COORDINATOR",
) -> str:
    """Create the incident room for a crisis and seat its members.

    `members` should be everyone who coordinates the crisis (the COO and the
    relevant employees). `correlation_id` ties the room — and every message in
    it — to the incident for audit/replay. Returns the new channel id.
    """
    return chat_store.create_channel(
        channel_type="incident",
        name=name or f"incident-{correlation_id}",
        members=members,
        creator=creator,
        correlation_id=correlation_id,
    )
