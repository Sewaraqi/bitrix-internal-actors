"""EMP-1: post tool against the in-process internal_chat store (no network)."""
import pytest

from services.employee.tools.internal_chat_client import InternalChatClient
from services.employee.tools.internal_chat_tool import InternalChatPostTool
from services.internal_chat import chat_store


@pytest.fixture
def chat_db(tmp_path, monkeypatch):
    monkeypatch.setenv("BITRIX_CHAT_DB", str(tmp_path / "chat.db"))


def _tool(agent_id="EMP-QA-17"):
    return InternalChatPostTool(InternalChatClient(agent_id))


def test_post_persists_and_returns_message(chat_db):
    cid = chat_store.create_channel("incident", "ht", ["EMP-QA-17"], creator="COO-1")
    result = _tool().run(channel_id=cid, body="Line 4 POSITIVE @COO-1")

    assert result.ok
    assert result.value["id"] is not None
    assert result.is_idempotent is False           # write → run once, never blind-retry
    # actually persisted in the store
    assert chat_store.get_messages(cid)[0]["body"] == "Line 4 POSITIVE @COO-1"


def test_post_by_non_member_is_surfaced_not_raised(chat_db):
    cid = chat_store.create_channel("group", "coo-only", [], creator="COO-1")
    result = _tool("OUTSIDER-1").run(channel_id=cid, body="hi")
    assert not result.ok and "403" in result.error
