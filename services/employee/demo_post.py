"""EMP-1 manual demo: the QA employee posts a message to internal_chat.

This is a live end-to-end check (needs an OPENAI_API_KEY), not an automated test.
internal_chat is in-process now, so there is no service to start — it writes to the
local SQLite store. It proves the persona prompt drives a real post.

Prereqs:
  1. Create a channel with EMP-QA-17 as a member and note its id, e.g.:
       python -c "from services.internal_chat import chat_store; \
print(chat_store.create_channel('incident','ht',['EMP-QA-17'],creator='COO-1'))"
  2. export EMPLOYEE_OPENAI_API_KEY=sk-...
     (optional: export BITRIX_CHAT_DB=/path/chat.db to share one store across steps)

Run:
  python -m services.employee.demo_post <CHANNEL_ID>
"""
from __future__ import annotations

import sys

from packages.agentkit.tool_executor import ToolExecutor
from packages.llm.llm_client import LlmClient, LlmConfig

from services.employee.agent.employee_agent import EmployeeAgent
from services.employee.app.config import Settings
from services.employee.personas.persona import load_persona
from services.employee.tools.internal_chat_client import InternalChatClient
from services.employee.tools.internal_chat_tool import InternalChatPostTool


def main(channel_id: str) -> None:
    settings = Settings()
    persona = load_persona(f"{settings.profiles_dir}/qa_employee.yaml")

    llm = LlmClient(LlmConfig(
        api_key=settings.openai_api_key,
        model_name=settings.openai_model,
        base_url=settings.openai_base_url,
        temperature=persona.temperature,
        seed=persona.seed,
    ))

    chat = InternalChatClient(persona.employee_id)
    executor = ToolExecutor(max_retries=0)
    executor.register(InternalChatPostTool(chat))

    agent = EmployeeAgent(llm, executor, persona)

    task = (
        f"You have just reviewed lab report LAB-781 for Line 4 and it reads POSITIVE for "
        f"salmonella at 0.82 confidence. Report this to the incident channel (channel_id="
        f"{channel_id}), mention @COO-1, and state the facts and your recommended next step."
    )
    print(f"\n[{persona.employee_id}] acting...\n")
    answer = agent.chat(task)
    print("Agent final answer:\n", answer)
    print("\nTrace:")
    for t in executor.get_traces():
        print(f"  step {t.step:>2} {t.phase:<8} {t.tool_name or '':<14} {t.details[:90]}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: python -m services.employee.demo_post <CHANNEL_ID>")
        raise SystemExit(2)
    main(sys.argv[1])
