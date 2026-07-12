# COO ↔ Internal Chat — Integration Checklist

The internal-chat side is **done**: the real `mcp_core` door
(`services/internal_chat/mcp/chat_tools.py`), the incident-room bootstrap
(`services/coordinator/bootstrap.py`), and the `chat:read`/`chat:write` grants are
in place. A working end-to-end reference lives in
`services/coordinator/tests/test_coo_chat_integration.py`.

Four things close the loop. Two are already done on the shared side; two are the
COO team's to wire once the COO app exists.

## The flow

```
open_incident_channel(...)                     seats COO + employees   [DONE, item 4]
  employee posts "@COO-1 ..."                  inbound
  Coordinator sees the mention -> wakes COO-1  the doorbell            [DONE]
  COO reads + replies via build_chat_client()  outbound               [COO wiring, items 1 & 3]
  reply lands back in the real store
```

## Status by item

| # | Item | Status | Where |
|---|------|--------|-------|
| 1 | Call the **real** chat tools (not the mock) | **COO to wire** | see snippet below |
| 2 | Allow `chat:read` / `chat:write` for the COO role | **DONE** | `guardrails/authorization.py` |
| 3 | An **activate callback** that runs the COO on wake-up | **COO to wire** | see snippet + reference test |
| 4 | Open the incident channel with the COO seated | **DONE** | `coordinator/bootstrap.py` |

## Item 1 — use the real chat door

The chat door exposes `chat.send_message` and `chat.read_channel` — the same
name as the COO's placeholder mock, so this is a drop-in:

```python
from services.internal_chat.mcp import build_chat_client, build_chat_tools

chat = build_chat_client()          # a ready MCPClient over the real store
# or fold the tools into the COO's own registry/catalog (category INTERNAL_CHAT):
# registry.register_all(build_chat_tools())
```

Every call carries the COO's identity via `ToolContext(caller_id="COO-1",
caller_role="coo")`; membership + authorization are enforced for you, and
failures come back as `ToolResult.failure` (never an exception).

## Item 3 — wake the COO

The coordinator already wakes any `@mentioned` agent; it just needs a callback
that runs the COO. Register it the same way the employee does with
`make_activator`:

```python
def coo_activate(agent_id: str, event) -> None:
    if agent_id != "COO-1":
        return
    # run the COO's real cycle here; it reads event.channel_id and acts
    # through build_chat_client() (see the reference test for a minimal version).

Coordinator(activate=coo_activate).poll_once()
```

The reference test `test_full_loop_employee_to_coo_and_back` shows a minimal
`coo_activate` that reads the channel and posts an acknowledgement through the
real door — replace its body with the COO's real reasoning cycle when the COO
engine is built.

## Not part of this integration

Filling the COO decision engine (`intake/`, `orchestration/`, `risk/`,
`execution/` — currently empty) is a separate build. Until then the COO can be
driven tool-by-tool through the door, but cannot reason autonomously.
