"""Coordinator end-to-end against the real chat_store + activation log (temp DBs)."""
import pytest

from services.coordinator import activation_store
from services.coordinator.events import ActivationEvent
from services.coordinator.watcher import Coordinator
from services.internal_chat import chat_store


@pytest.fixture
def dbs(tmp_path, monkeypatch):
    monkeypatch.setenv("BITRIX_CHAT_DB", str(tmp_path / "chat.db"))
    monkeypatch.setenv("BITRIX_COORD_DB", str(tmp_path / "coord.db"))


def test_employee_post_activates_coo_and_logs(dbs):
    cid = chat_store.create_channel(
        "incident", "ht", ["EMP-QA-17"], creator="COO-1", correlation_id="HT-2026-001"
    )
    chat_store.post(cid, "EMP-QA-17", "Salmonella suspected on Line 4 @COO-1")

    woken: list[str] = []
    coord = Coordinator(activate=lambda agent_id, ev: woken.append(agent_id))
    fired = coord.poll_once()

    assert woken == ["COO-1"]                       # the crisis chain: COO auto-activated
    assert [a for a, _ in fired] == ["COO-1"]
    log = activation_store.list_all()
    assert len(log) == 1
    assert log[0]["agent_id"] == "COO-1"
    assert log[0]["correlation_id"] == "HT-2026-001"
    assert log[0]["event_kind"] == "CHAT_MESSAGE"


def test_poll_is_incremental_no_duplicate_activation(dbs):
    cid = chat_store.create_channel("group", "x", ["EMP-QA-17"], creator="COO-1")
    chat_store.post(cid, "EMP-QA-17", "first @COO-1")

    coord = Coordinator(activate=lambda agent_id, ev: None)
    assert len(coord.poll_once()) == 1
    assert coord.poll_once() == []                  # nothing new -> no re-activation

    chat_store.post(cid, "EMP-QA-17", "second @COO-1")
    assert len(coord.poll_once()) == 1              # only the new message fires


def test_cursor_persists_across_restart(dbs):
    """A fresh Coordinator (simulating a process restart) resumes from the durable
    cursor instead of re-reading history and re-activating every past mention."""
    cid = chat_store.create_channel("group", "x", ["EMP-QA-17"], creator="COO-1")
    chat_store.post(cid, "EMP-QA-17", "first @COO-1")

    woken_a: list[str] = []
    assert len(Coordinator(activate=lambda a, ev: woken_a.append(a)).poll_once()) == 1
    assert woken_a == ["COO-1"]

    # Brand-new instance = restart. Its cursor is loaded from disk, not reset.
    woken_b: list[str] = []
    assert Coordinator(activate=lambda a, ev: woken_b.append(a)).poll_once() == []
    assert woken_b == []                                # no duplicate wake-up storm

    # A genuinely new message still fires for the restarted coordinator.
    chat_store.post(cid, "EMP-QA-17", "second @COO-1")
    assert len(Coordinator(activate=lambda a, ev: woken_b.append(a)).poll_once()) == 1
    assert woken_b == ["COO-1"]


def test_own_mention_does_not_wake_sender(dbs):
    cid = chat_store.create_channel("group", "x", ["EMP-QA-17", "COO-1"], creator="COO-1")
    chat_store.post(cid, "EMP-QA-17", "note @EMP-QA-17 and @COO-1")

    woken: list[str] = []
    Coordinator(activate=lambda agent_id, ev: woken.append(agent_id)).poll_once()
    assert woken == ["COO-1"]


def test_scenario_event_via_submit(dbs):
    woken: list[str] = []
    coord = Coordinator(activate=lambda agent_id, ev: woken.append(agent_id))
    coord.submit(ActivationEvent(kind="SCENARIO_EVENT", source="scenario", name="SUSPICIOUS_SAMPLE"))

    assert woken == ["EMP-QA-17", "COO-1"]
    assert len(activation_store.list_all()) == 2
