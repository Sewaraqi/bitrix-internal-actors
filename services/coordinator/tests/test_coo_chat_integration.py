"""End-to-end: the COO<->Internal-Chat loop through the REAL mcp_core door.

This is the whole integration proven in one place, and doubles as the reference
the COO team copies for their own wiring:

  bootstrap incident room (COO + employee)
    -> employee posts "@COO-1 ..."          (Direction 1: inbound)
    -> Coordinator sees it, wakes COO-1      (the doorbell — already ours)
    -> COO's activate callback reads + replies via build_chat_client()  (Direction 2)
    -> reply lands back in the real store, mentioning the employee

No COO reasoning engine is needed to prove the plumbing: the callback below is a
stand-in for the COO's real cycle. Everything it uses — the tools, the client,
the authorization — is the shipped, shared contract.
"""
import asyncio

import pytest

from mcp_core import ToolContext
from services.coo_agent.app.guardrails.authorization import Authorizer
from services.coordinator import activation_store  # noqa: F401  (temp DB via env)
from services.coordinator.bootstrap import open_incident_channel
from services.coordinator.watcher import Coordinator
from services.internal_chat import chat_store
from services.internal_chat.mcp import build_chat_client


@pytest.fixture
def dbs(tmp_path, monkeypatch):
    monkeypatch.setenv("BITRIX_CHAT_DB", str(tmp_path / "chat.db"))
    monkeypatch.setenv("BITRIX_COORD_DB", str(tmp_path / "coord.db"))


def _make_coo_activator(replies: list[str]):
    """A stand-in for the COO team's activate callback (their item 3).

    On being woken for COO-1, it reads the channel and posts an acknowledgement
    through the real chat door — exactly how the real COO cycle would act. It
    also runs each call past the Authorizer, mirroring the COO's guardrail chain.
    """
    client = build_chat_client()
    authz = Authorizer()
    ctx = ToolContext(caller_id="COO-1", caller_role="coo")

    async def _act(channel_id: str) -> None:
        read_spec = (await client.list_tools())  # tool specs available to the COO
        # authority chain: role must hold the tool's permission before it runs
        for spec in read_spec:
            if spec.name in {"chat.read_channel", "chat.send_message"}:
                assert authz.authorize_tool(spec, ctx).allowed

        history = await client.call_tool("chat.read_channel", {"channel": channel_id}, ctx)
        assert history.ok
        latest = history.value.messages[-1].body
        replies.append(latest)

        sent = await client.call_tool(
            "chat.send_message",
            {"channel": channel_id, "body": "Acknowledged, holding Line 4 @EMP-QA-17"},
            ctx,
        )
        assert sent.ok

    def activate(agent_id: str, event) -> None:
        if agent_id == "COO-1" and event.channel_id:
            asyncio.run(_act(event.channel_id))

    return activate


def test_full_loop_employee_to_coo_and_back(dbs):
    # Item 4: coordination opens the incident room with the COO seated.
    cid = open_incident_channel("HT-2026-001", members=["COO-1", "EMP-QA-17"])

    # Direction 1: the employee reports into the room.
    chat_store.post(cid, "EMP-QA-17", "Salmonella suspected on Line 4 @COO-1")

    # The doorbell + the COO stand-in (items 1 & 3) close the loop.
    coo_saw: list[str] = []
    coord = Coordinator(activate=_make_coo_activator(coo_saw))
    fired = coord.poll_once()

    # The COO was woken by the mention...
    assert [a for a, _ in fired] == ["COO-1"]
    # ...it read the employee's report through the real door...
    assert coo_saw == ["Salmonella suspected on Line 4 @COO-1"]
    # ...and its reply is now in the real store, attributed to COO-1.
    msgs = chat_store.get_messages(cid)
    assert msgs[-1]["sender_id"] == "COO-1"
    assert "Acknowledged" in msgs[-1]["body"]
    assert msgs[-1]["mentions"] == ["EMP-QA-17"]
    assert msgs[-1]["correlation_id"] == "HT-2026-001"


def test_incident_channel_seats_the_coo(dbs):
    cid = open_incident_channel("HT-2026-002", members=["COO-1", "EMP-QA-17"])
    member_ids = {m["agent_id"] for m in chat_store.get_members(cid)}
    assert {"COO-1", "EMP-QA-17"}.issubset(member_ids)
    assert chat_store.channel_correlation(cid) == "HT-2026-002"
