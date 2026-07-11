"""Durable memory: cursors survive restart; episodes recall + dedupe."""
import json

import pytest

from packages.agentkit.tool_executor import ToolExecutor

from services.coordinator.events import ActivationEvent
from services.coordinator.watcher import Coordinator
from services.employee.agent.employee_agent import EmployeeAgent
from services.employee.domain.memory import EmployeeMemory
from services.employee.domain.perception import Perception
from services.employee.personas.persona import load_persona
from services.employee.tests.conftest import PERSONAS_DIR
from services.employee.tools.internal_chat_client import InternalChatClient
from services.employee.tools.internal_chat_tool import InternalChatPostTool
from services.employee.worker.activation import EmployeeRuntime, make_activator
from services.internal_chat import chat_store


class FakeLlm:
    def __init__(self, responses):
        self._responses = list(responses)

    def invoke(self, messages):
        # Remember the last prompt so a test can assert on recall content.
        self.last_user = next(
            (m["content"] for m in reversed(messages) if m["role"] == "user"), ""
        )
        return self._responses.pop(0)


@pytest.fixture
def dbs(tmp_path, monkeypatch):
    monkeypatch.setenv("BITRIX_CHAT_DB", str(tmp_path / "chat.db"))
    monkeypatch.setenv("BITRIX_COORD_DB", str(tmp_path / "coord.db"))
    monkeypatch.setenv("BITRIX_EMPLOYEE_DB", str(tmp_path / "emp.db"))


# --- store unit tests ---

def test_cursor_roundtrip_and_survives_restart(dbs):
    EmployeeMemory("EMP-QA-17").set_cursor("CH-1", "2026-01-01T00:00:00.000000+00:00")
    # A fresh instance (a "restart") still sees it — it is durable.
    assert EmployeeMemory("EMP-QA-17").get_cursor("CH-1") == "2026-01-01T00:00:00.000000+00:00"
    assert EmployeeMemory("EMP-QA-17").get_cursor("CH-unknown") is None


def test_episodes_recent_filter_and_has_acted_on(dbs):
    m = EmployeeMemory("EMP-QA-17")
    m.remember("ACTIVATED", ref="e1")
    m.remember("ACTED", ref="post_message", summary="posted report")
    assert m.recent(kind="ACTED")[0]["summary"] == "posted report"
    assert [e["kind"] for e in m.recent()][0] == "ACTED"   # newest first
    assert m.has_acted_on("post_message") is True
    assert m.has_acted_on("nope") is False


# --- integration ---

def _qa_runtime(llm, tmp_path_db_ok=True):
    persona = load_persona(PERSONAS_DIR / "qa_employee.yaml")
    memory = EmployeeMemory(persona.employee_id)
    chat = InternalChatClient(persona.employee_id)
    executor = ToolExecutor(max_retries=0)
    executor.register(InternalChatPostTool(chat))
    agent = EmployeeAgent(llm, executor, persona)
    perception = Perception(chat, cursors=memory)     # durable cursors
    return EmployeeRuntime(agent=agent, perception=perception, memory=memory, executor=executor)


def test_durable_cursor_prevents_re_observing_after_restart(dbs):
    cid = chat_store.create_channel("incident", "ht", ["EMP-QA-17", "COO-1"], creator="COO-1")
    chat_store.post(cid, "COO-1", "first message")

    mem1 = EmployeeMemory("EMP-QA-17")
    chat = InternalChatClient("EMP-QA-17")
    p1 = Perception(chat, cursors=mem1)
    assert len(p1.gather().observations) == 1        # sees the message once

    # "Restart": brand-new perception + memory instance, same employee/db.
    p2 = Perception(InternalChatClient("EMP-QA-17"), cursors=EmployeeMemory("EMP-QA-17"))
    assert p2.gather().is_empty()                    # cursor was durable -> nothing re-observed


def test_action_is_recorded_and_recalled(dbs):
    cid = chat_store.create_channel("incident", "ht", ["EMP-QA-17", "COO-1"], creator="COO-1")
    chat_store.post(cid, "COO-1", "please report @EMP-QA-17")

    llm = FakeLlm([
        json.dumps({"action": "post_message",
                    "args": {"channel_id": cid, "body": "LAB-781 POSITIVE @COO-1"}}),
        json.dumps({"action": "final_answer", "answer": "Reported."}),
    ])
    runtime = _qa_runtime(llm)
    Coordinator(activate=make_activator({"EMP-QA-17": runtime})).poll_once()

    acted = runtime.memory.recent(kind="ACTED")
    assert len(acted) == 1 and "post_message" in acted[0]["ref"]


def test_recall_is_injected_into_prompt_on_second_activation(dbs):
    cid = chat_store.create_channel("incident", "ht", ["EMP-QA-17", "COO-1"], creator="COO-1")

    # First activation: COO asks, employee reports.
    chat_store.post(cid, "COO-1", "report status @EMP-QA-17")
    llm = FakeLlm([
        json.dumps({"action": "post_message",
                    "args": {"channel_id": cid, "body": "LAB-781 POSITIVE @COO-1"}}),
        json.dumps({"action": "final_answer", "answer": "Reported."}),
    ])
    runtime = _qa_runtime(llm)
    coord = Coordinator(activate=make_activator({"EMP-QA-17": runtime}))
    coord.poll_once()

    # Second activation: the recall block must now carry the earlier action so the
    # employee can choose not to repeat it.
    chat_store.post(cid, "COO-1", "any update @EMP-QA-17")
    runtime.agent._llm._responses = [   # reuse the same FakeLlm, new script
        json.dumps({"action": "final_answer", "answer": "Already reported; nothing new."}),
    ]
    coord.poll_once()
    assert "ALREADY DONE" in runtime.agent._llm.last_user
    # Still exactly one report in the channel — no duplicate.
    reports = [m for m in chat_store.get_messages(cid)
               if m["sender_id"] == "EMP-QA-17" and "LAB-781" in m["body"]]
    assert len(reports) == 1
