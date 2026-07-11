"""The full chain: coordinator activates an employee, who then perceives and acts.

Fully mocked LLM + real in-process chat_store + real coordinator. No network."""
import json

import pytest

from packages.agentkit.tool_executor import ToolExecutor

from services.coordinator.events import ActivationEvent
from services.coordinator.watcher import Coordinator
from services.employee.agent.employee_agent import EmployeeAgent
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
        return self._responses.pop(0)


@pytest.fixture
def dbs(tmp_path, monkeypatch):
    monkeypatch.setenv("BITRIX_CHAT_DB", str(tmp_path / "chat.db"))
    monkeypatch.setenv("BITRIX_COORD_DB", str(tmp_path / "coord.db"))


def _qa_runtime(llm) -> EmployeeRuntime:
    persona = load_persona(PERSONAS_DIR / "qa_employee.yaml")
    chat = InternalChatClient(persona.employee_id)
    executor = ToolExecutor(max_retries=0)
    executor.register(InternalChatPostTool(chat))
    agent = EmployeeAgent(llm, executor, persona)
    return EmployeeRuntime(agent=agent, perception=Perception(chat))


def test_mention_activates_employee_who_then_replies(dbs):
    cid = chat_store.create_channel(
        "incident", "ht", ["EMP-QA-17", "COO-1"], creator="COO-1",
        correlation_id="HT-2026-001",
    )
    # The COO asks the QA employee for a status update.
    chat_store.post(cid, "COO-1", "status update please @EMP-QA-17")

    # The employee's scripted reasoning: post a reply, then finish.
    llm = FakeLlm([
        json.dumps({"action": "post_message",
                    "args": {"channel_id": cid,
                             "body": "On it — Line 4 halted, sampling underway."}}),
        json.dumps({"action": "final_answer", "answer": "Replied to the COO."}),
    ])
    runtimes = {"EMP-QA-17": _qa_runtime(llm)}

    coord = Coordinator(activate=make_activator(runtimes))
    coord.poll_once()      # coordinator sees the mention -> activates EMP-QA-17 -> it acts

    replies = [m for m in chat_store.get_messages(cid) if m["sender_id"] == "EMP-QA-17"]
    assert any("Line 4 halted" in m["body"] for m in replies)


def test_activation_for_unknown_agent_is_ignored(dbs):
    """A mention of an agent we don't run here (e.g. the COO) must not crash."""
    cid = chat_store.create_channel("group", "x", ["EMP-QA-17", "COO-1"], creator="COO-1")
    chat_store.post(cid, "EMP-QA-17", "over to you @COO-1")

    coord = Coordinator(activate=make_activator({}))  # no runtimes registered
    coord.poll_once()                                  # should be a no-op, not an error


def test_employee_with_nothing_new_does_not_act(dbs):
    """Activated but no unseen observations -> no LLM call, no post."""
    cid = chat_store.create_channel("group", "x", ["EMP-QA-17"], creator="COO-1")
    llm = FakeLlm([])  # would IndexError if the loop tried to run
    runtime = _qa_runtime(llm)
    # Perceive once so the cursor is caught up (nothing new remains).
    runtime.perception.gather()

    event = ActivationEvent(kind="CHAT_MESSAGE", source="internal_chat",
                            channel_id=cid, actor_id="COO-1", mentions=["EMP-QA-17"])
    assert runtime.activate(event) is None
