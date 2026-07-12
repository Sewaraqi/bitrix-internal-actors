# Internal Chat — Code, Flow, Gaps, and How to Plug In

The internal chat is a tiny **Slack-style message backend** — a SQLite store with
channels, membership, and messages. **No LLM, no reasoning.** All intelligence
lives in the agents that talk *through* it; agents never touch each other's
memory, they only exchange messages here.

This doc explains the code, the end-to-end flow with the employee and COO, the
known gaps, and how a new agent (e.g. the CEO) plugs in.

> **Branch note (2026-07):** chat + coordinator + COO + the mcp_core door live on
> `internal-chat-inprocess`. The full **employee** agent implementation lives on
> `origin/employee-agent` (moved there to keep this branch clean for the COO-Agent
> merge). So the employee half of the flow below is real code, just on the other
> branch until they are merged.

---

## 1. The code, file by file

### The store (the backend) — `services/internal_chat/chat_store.py`

Plain SQLite, three tables:

- `channels` — `id, type (direct|group|announcement|incident), name, correlation_id, created_at`
- `memberships` — `channel_id, agent_id, role, joined_at`
- `messages` — `id, channel_id, sender_id, body, source, trust_label, mentions, correlation_id, created_at`

Key functions: `create_channel`, `add_member`, `is_member`, `get_members`,
`list_channels`, `post`, `get_message`, `get_messages(channel_id, since=)`, and
`all_messages_since()` (**infrastructure-only** — the coordinator's whole-world view;
agents must not use it).

Two things it adds over a plain email store:

- **Membership** — you can only read/post where you belong.
- **Trust labels** — every body is stored **verbatim as data**, tagged
  `internal` / `external` / `untrusted`, and never executed as instructions
  (the prompt-injection boundary).

### Two "doors" into the store (same backend, two plug shapes)

| Door | For whom | Files | Tools |
|------|----------|-------|-------|
| **agentkit** tools | employee (agentkit agents) | `services/internal_chat/tools/` | `Create_Channel`, `Post_Message`, `Read_Channel` |
| **mcp_core** door | COO, CEO (mcp_core agents) | `services/internal_chat/mcp/chat_tools.py` | `chat.send_message`, `chat.read_channel` |

The mcp_core door returns typed payloads from `packages/schemas`
(`MessageReceipt`, `ChannelHistory`) and hands callers a ready client via
`build_chat_client()`.

### The coordinator (the "doorbell") — `services/coordinator/`

Chat is dumb — it only stores. The coordinator turns *"a message was posted"*
into *"wake up agent X"*:

- `watcher.py` — `poll_once()`: reads new messages across all channels
  (`all_messages_since` + a cursor), wraps each as an `ActivationEvent`, routes
  it, activates the right agents, advances the cursor so nothing fires twice.
  `submit()` feeds a non-chat event (e.g. a scenario trigger) through the same path.
- `rules.py` — `route()`: for a chat message, wake everyone `@mentioned` (never
  the sender); for a scenario event, a fixed safety map.
- `activation_store.py` — an audit log: one row per "event X woke agent Y at T"
  (for replay).
- `bootstrap.py` — `open_incident_channel()`: opens the crisis room and seats the
  COO + employees.

---

## 2. The full flow — how it starts and triggers

```text
[0] START — a crisis begins
    coordinator/scenario calls open_incident_channel("HT-2026-001", ["COO-1","EMP-QA-17"])
        -> chat_store creates an `incident` channel, seats both, tags it with the correlation_id

[1] EMPLOYEE REPORTS  (inbound)
    employee's ReAct cycle decides to act -> Post_Message tool
        -> chat_store.post(channel, "EMP-QA-17", "Salmonella on Line 4 @COO-1")
        -> the message sits in the store; "@COO-1" is parsed into mentions

[2] THE DOORBELL
    coordinator.poll_once() sees the new message
        -> rules.route(): "@COO-1 mentioned, sender is EMP-QA-17 -> wake COO-1"
        -> activation_store logs it
        -> calls activate("COO-1", event)

[3] COO ACTS  (outbound)
    the COO's activate callback runs its cycle:
        -> chat.read_channel  -> reads the employee's report (typed history)
        -> ...decides...
        -> chat.send_message  -> "Acknowledged, holding Line 4 @EMP-QA-17"
        -> the reply lands back in the store

[4] LOOP CONTINUES
    the employee polls (Read_Channel with `since`), sees the COO's reply, reacts...
```

Two ways a flow can **start**:

- **From chat** — an `@mention` (steps above).
- **From a scenario** — `coordinator.submit(ActivationEvent(kind="SCENARIO_EVENT",
  name="SUSPICIOUS_SAMPLE"))` wakes a fixed set (QA employee + COO) with no message.
  This is how the very first trigger happens before anyone has posted.

**Proven today:** `services/coordinator/tests/test_coo_chat_integration.py` runs
steps 0->3 end-to-end with the real store and door.

---

## 3. The gaps (honest)

| Gap | Impact | Whose |
|-----|--------|-------|
| Employee is on a different branch (`employee-agent`) | Full loop not in one tree yet; the e2e test uses a COO stand-in, not the real employee | merge later |
| COO decision engine mostly empty (`orchestration`, `risk`, `execution` stubs; `intake` just started) | COO can't reason autonomously yet — only driven tool-by-tool | COO team |
| COO not yet wired to the real tool/callback (items 1 & 3) | Their `chat.send_message` is still a mock; needs the one-line swap + activate callback | COO team (see `docs/coo_chat_integration.md`) |
| Reproducibility — wall-clock timestamps, `uuid4` ids | Runs aren't byte-for-byte replayable | deferred (blocked on shared Time service) |
| No push notifications — activation is by polling | Fine now; a real event bus would replace the poll with no change to rules/activation | by design for now |
| Event-model mismatch — coordinator `ActivationEvent` vs COO `schemas.CrisisEvent` | When the COO ingests directly, needs a small mapper | future, COO side |

---

## 4. How the CEO (or any new mcp_core agent) uses the chat

The whole integration surface is **one import + two calls**. A new agent does
**not** touch the SQLite store or know anything about it.

```python
from services.internal_chat.mcp import build_chat_client
from mcp_core import ToolContext

chat = build_chat_client()                       # a ready MCPClient over the real store
ctx  = ToolContext(caller_id="CEO-1", caller_role="ceo")   # identity travels with every call

# READ a channel it belongs to -> ToolResult[ChannelHistory]
history = await chat.call_tool("chat.read_channel", {"channel": cid}, ctx)
for m in history.value.messages:
    ...  # m.sender, m.body, m.trust_label, m.mentions

# SEND a message -> ToolResult[MessageReceipt]
res = await chat.call_tool(
    "chat.send_message",
    {"channel": cid, "body": "Approving the recall @COO-1"},
    ctx,
)
```

Four rules a new caller must respect (all already enforced for them):

1. **Identity comes from `ctx.caller_id`** — there is no `sender_id` argument to spoof.
2. **You can only read/post where you're a member** — a non-member gets
   `ToolResult.failure` with `ErrorCode.UNAUTHORIZED`, never a crash. Add the agent
   first (`chat_store.add_member`, or seed it in `open_incident_channel`).
3. **Permissions** — the role needs `chat:read` / `chat:write`. The CEO role
   already has both (in `services/coo_agent/app/guardrails/authorization.py`); a
   brand-new role adds them there.
4. **To get woken** — register an `activate(agent_id, event)` callback with the
   coordinator (see the employee's `make_activator` / the COO reference). Then any
   `@CEO-1` mention wakes it.

**In short:** to *speak* -> `build_chat_client()` + two calls. To *hear* -> be a
channel member + register an activate callback. That is the entire contract; a new
team needs nothing from inside the chat.

---

## Cross-references

- Backend + quickstart: [`../README.md`](../README.md)
- COO integration checklist: [`../../../docs/coo_chat_integration.md`](../../../docs/coo_chat_integration.md)
- mcp_core adapter status: [`../../../docs/internal_chat_mcp_core_leftover.md`](../../../docs/internal_chat_mcp_core_leftover.md)
- Reproducibility follow-up: [`../../../docs/internal_chat_reproducibility_leftover.md`](../../../docs/internal_chat_reproducibility_leftover.md)
- Reference end-to-end test: `services/coordinator/tests/test_coo_chat_integration.py`
