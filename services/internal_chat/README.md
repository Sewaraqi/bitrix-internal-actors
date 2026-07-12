# Internal Chat (BitriX Internal Messaging System)

A small **message store** that agents talk *through* — the chat channel of the
HappyTuna crisis simulation. Think "a tiny Slack backend," not a chatbot: it has
**no LLM and no reasoning**. All intelligence lives in the agents that use it.

It is modeled on the Email System: a plain **SQLite** module + a few tools, runs
in-process with the Python standard library. No web server, no Kafka, no login
tokens.

---

## What it does

- **Channels** — `direct` (1:1), `group`, `announcement`, `incident` (crisis room).
- **Membership** — who is in a channel. You can only read/post where you belong.
- **Messages** — post, and read history (oldest first, or only new ones via `since`).
- **Trust labels** — every message body is stored **verbatim as data** and tagged
  `internal` / `external` / `untrusted`. It is never treated as instructions
  (prompt-injection boundary).

## What it does NOT do

- No HTTP API, no Kafka, no JWT/auth tokens.
- It does **not** push notifications. A reader **polls** for new messages.
- It does not decide who reacts to a message — the **coordinator** does that
  (see `services/coordinator/`).

---

## The flow (how the crisis chain works)

```text
1. QA employee posts to the incident channel:
      "Salmonella suspected on Line 4 @COO-1"          → stored in chat
2. Coordinator polls chat, sees the new message         → services/coordinator
3. Rule: "@COO-1 mentioned" → activate the COO          → COO wakes up
4. COO reads the channel and acts.
```

Chat just stores the message. The **coordinator** turns "a message was posted"
into "wake up agent X." That keeps chat dumb and reusable.

---

## How to use it

There are two ways in, depending on who you are.

### A. As an agent — use the tools

The tools are `ToolBase` tools (from `packages/agentkit`). Register them with a
ToolExecutor / ReAct loop.

| Tool | What it does |
|------|--------------|
| `Create_Channel` | open a room and seed its members (you become the owner) |
| `Post_Message`   | post to a channel you belong to (`@agent-id` to mention) |
| `Read_Channel`   | read a channel you belong to (pass `since` to get only new messages) |

```python
from services.internal_chat.tools.create_channel import CreateChannel
from services.internal_chat.tools.post_message import PostMessage
from services.internal_chat.tools.read_channel import ReadChannel

create, post, read = CreateChannel(), PostMessage(), ReadChannel()

ch = create.run(creator="COO-1", type="incident", name="ht-crisis",
                members=["EMP-QA-17"], correlation_id="HT-2026-001")
channel_id = ch.value.rsplit("ID: ", 1)[1]

post.run(sender_id="EMP-QA-17", channel_id=channel_id,
         body="Salmonella suspected on Line 4 @COO-1")

print(read.run(agent_id="COO-1", channel_id=channel_id).value)
```

Membership is enforced: a non-member gets an error, not the data.

### B. As a service/client — call the store directly

`chat_store` is the backend. Agents inside the company simulation can call it
in-process (the employee agent does this via `InternalChatClient`).

```python
from services.internal_chat import chat_store

cid = chat_store.create_channel("incident", "ht", ["EMP-QA-17"],
                                creator="COO-1", correlation_id="HT-2026-001")
chat_store.post(cid, "EMP-QA-17", "Salmonella suspected @COO-1")
msgs = chat_store.get_messages(cid)                    # a member's view of one channel
```

Key functions: `create_channel`, `add_member`, `is_member`, `list_channels`,
`post`, `get_message`, `get_messages(channel_id, since=)`.

> `all_messages_since()` is for **infrastructure only** (the coordinator) — it
> reads across *all* channels. Agents must not use it; they read only channels
> they belong to.

### C. As a shared-contract agent (COO / CEO) — use the mcp_core client

Agents that speak the shared `mcp_core` tool contract don't touch `chat_store` or
the `agentkit` tools at all. They get a ready `MCPClient` and call two tools. This
is the whole cross-agent integration surface — internal chat owns it; callers just
walk through the door.

```python
from services.internal_chat.mcp import build_chat_client
from mcp_core import ToolContext

chat = build_chat_client()                       # an MCPClient over the real store
ctx = ToolContext(caller_id="COO-1", caller_role="coo")

# WRITE — identity comes from ctx, NOT an argument. Returns ToolResult[MessageReceipt].
receipt = await chat.call_tool("chat.send_message",
                               {"channel": cid, "body": "Line A halted @EMP-QA-17"}, ctx)

# READ — ToolResult[ChannelHistory]; pass `since` for polling.
history = await chat.call_tool("chat.read_channel", {"channel": cid}, ctx)
```

| Tool | Side effect | Permission | Returns |
|------|-------------|------------|---------|
| `chat.send_message` | WRITE | `chat:write` | `ToolResult[MessageReceipt]` |
| `chat.read_channel` | READ  | `chat:read`  | `ToolResult[ChannelHistory]` |

- Membership authorizes every call; a non-member gets `ToolResult.failure` with
  `ErrorCode.UNAUTHORIZED` — never an exception across the tool boundary.
- `chat.send_message` matches the COO's placeholder tool name, so swapping the
  mock for this real tool is a one-line registry change on the caller's side.
- Payload types live in `packages/schemas` (`MessageReceipt`, `ChannelHistory`,
  `ChatMessage`). Code: `services/internal_chat/mcp/chat_tools.py`.

---

## Configuration

- `BITRIX_CHAT_DB` — path to the SQLite file. Defaults to
  `services/internal_chat/data/chat.db`. Tests point it at a temp file.

There is nothing else to configure and nothing to start — importing the module
creates the tables on first use.

---

## Run the tests

```bash
python -m pytest services/internal_chat/tests/test_chat_tools.py
```

Covers: the crisis slice (employee posts → COO reads), membership isolation,
untrusted content stored verbatim, and `since` polling.

---

## Design notes / boundaries

- **Agents communicate only through this system** (KB §1.8, §8) — no agent reads
  another agent's memory.
- **Kept minimal on purpose** (KB §12): a small system with explicit state and
  controlled tools beats a big one with uncontrolled chatter. The heavier
  FastAPI + Postgres + Kafka + outbox version was intentionally removed.
- **Reproducibility** is not complete yet: timestamps use wall-clock and ids use
  `uuid4`, so runs aren't byte-for-byte replayable. See
  [`docs/internal_chat_reproducibility_leftover.md`](../../docs/internal_chat_reproducibility_leftover.md).
- **Aligning with the COO agent** (its `mcp_core` tool contract) is a planned
  follow-up. See [`docs/internal_chat_mcp_core_leftover.md`](../../docs/internal_chat_mcp_core_leftover.md).
```
