"""EMP-1 slice: a persona-driven agent posts to internal_chat (in-process store).

FakeLlm plays the QA employee's reasoning (call post_message, then finish);
the real chat_store (temp SQLite) plays internal_chat. No network, no real model.
"""
import json

import pytest

from packages.agentkit.tool_executor import ToolExecutor

from services.employee.agent.employee_agent import EmployeeAgent
from services.employee.personas.persona import load_persona
from services.employee.tests.conftest import PERSONAS_DIR
from services.employee.tools.internal_chat_client import InternalChatClient
from services.employee.tools.internal_chat_tool import InternalChatPostTool
from services.internal_chat import chat_store


class FakeLlm:
    def __init__(self, responses):
        self._responses = list(responses)

    def invoke(self, messages):
        return self._responses.pop(0)


@pytest.fixture
def chat_db(tmp_path, monkeypatch):
    monkeypatch.setenv("BITRIX_CHAT_DB", str(tmp_path / "chat.db"))


def test_qa_persona_posts_via_react_loop(chat_db):
    persona = load_persona(PERSONAS_DIR / "qa_employee.yaml")
    cid = chat_store.create_channel(
        "incident", "ht", [persona.employee_id], creator="COO-1"
    )

    llm = FakeLlm([
        json.dumps({"action": "post_message",
                    "args": {"channel_id": cid,
                             "body": "LAB-781 POSITIVE for salmonella on Line 4 @COO-1"}}),
        json.dumps({"action": "final_answer", "answer": "Reported to the incident channel."}),
    ])
    chat = InternalChatClient(persona.employee_id)
    ex = ToolExecutor(max_retries=0)
    ex.register(InternalChatPostTool(chat))
    agent = EmployeeAgent(llm, ex, persona)

    answer = agent.chat("Handle the LAB-781 result.")

    assert answer == "Reported to the incident channel."
    posted = chat_store.get_messages(cid)
    assert len(posted) == 1
    assert "salmonella" in posted[0]["body"]
    assert agent.employee_id == "EMP-QA-17"
