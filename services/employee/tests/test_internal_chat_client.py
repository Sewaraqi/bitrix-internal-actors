"""EMP-2: internal_chat in-process client (read/write against the real store)."""
import pytest

from services.employee.tools.internal_chat_client import ChatError, InternalChatClient
from services.internal_chat import chat_store


@pytest.fixture
def chat_db(tmp_path, monkeypatch):
    monkeypatch.setenv("BITRIX_CHAT_DB", str(tmp_path / "chat.db"))


def test_list_channels_and_fetch_history_with_since(chat_db):
    cid = chat_store.create_channel(
        "incident", "ht", ["EMP-QA-17"], creator="COO-1", correlation_id="HT-2026-001"
    )
    chat_store.post(cid, "COO-1", "status?")
    client = InternalChatClient("EMP-QA-17")

    assert client.list_channels()[0]["id"] == cid

    first = client.fetch_history(cid)
    assert first[0]["body"] == "status?"

    # `since` polls only newer messages — this is how the employee avoids re-reading.
    chat_store.post(cid, "COO-1", "second")
    newer = client.fetch_history(cid, since=first[0]["created_at"])
    assert [m["body"] for m in newer] == ["second"]


def test_post_returns_persisted_message(chat_db):
    cid = chat_store.create_channel("incident", "ht", ["EMP-QA-17"], creator="COO-1")
    client = InternalChatClient("EMP-QA-17")
    msg = client.post_message(cid, "Line 4 POSITIVE @COO-1")
    assert msg["body"] == "Line 4 POSITIVE @COO-1"
    assert msg["mentions"] == ["COO-1"]
    assert msg["sender_id"] == "EMP-QA-17"


def test_non_member_read_or_write_raises_chaterror(chat_db):
    cid = chat_store.create_channel("group", "coo-only", [], creator="COO-1")
    outsider = InternalChatClient("OUTSIDER-1")
    with pytest.raises(ChatError):
        outsider.fetch_history(cid)
    with pytest.raises(ChatError):
        outsider.post_message(cid, "hi")
