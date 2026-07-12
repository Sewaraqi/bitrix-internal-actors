# Internal Chat — `mcp_core` Alignment (DONE 2026-07)

> **Status:** ✅ SHIPPED. Both blockers cleared (COO-Agent merged into
> `internal-chat-inprocess`, `mcp_core`/`schemas` now present), so the adapter was
> built as described below. It lives in `services/internal_chat/mcp/chat_tools.py`:
> `SendChatMessageTool` (`chat.send_message`, WRITE → `ToolResult[MessageReceipt]`)
> and `ReadChannelTool` (`chat.read_channel`, READ → `ToolResult[ChannelHistory]`),
> plus `build_chat_client()`. A `ChannelHistory`/`ChatMessage` schema was added to
> `packages/schemas`, and `chat_store.get_members()` backs `delivered_to`.
> `chat_store` and the existing `agentkit` tools/employee client are unchanged.
> Tests: `services/internal_chat/tests/test_mcp_chat_tools.py`.
>
> **Still on the COO side (not ours):** actually registering this real tool in the
> COO's registry in place of the `chat.send_message` mock in
> `services/coo_agent/app/tools/mcp_clients.py`. The names match, so it's a one-line
> swap for that team. The historical build notes below are retained for reference.

> **(Original status)** NOT started. Blocked on two things (below). This file records
> exactly what to build so it can be picked up cleanly once unblocked. Do not
> build the adapter before both blockers clear, or it will target a contract
> that may still change.

---

## Why this exists

Internal Chat (on `main`) exposes its tools using **`packages/agentkit`**
(`ToolBase` → `ToolResult{value, error, is_idempotent}`, sync `run(...)`).

The **COO-Agent branch** expects every tool to follow **`packages/mcp_core`**
instead. Same *job*, different *shape*. For the COO (and later the CEO) to call
internal chat, chat needs a thin adapter that speaks `mcp_core`.

Nothing about `chat_store` changes — the adapter is a wrapper, not a rewrite.

---

## Blockers (must both clear first)

| # | Blocker | Owner |
|---|---------|-------|
| 1 | `packages/mcp_core` + `packages/schemas` only exist on the **COO-Agent branch**, not on `main`. | merge / platform |
| 2 | The team has **not formally agreed** that `mcp_core` is the shared tool contract for all systems. | COO author + you |

Also unresolved (bigger than chat): there are **two `agentkit` packages** — `main`
has `tool_base.py`/`tool_agent.py`; COO-Agent has `tool_manager.py`. These must be
reconciled at merge time.

---

## What `mcp_core` expects (the target contract)

From `packages/mcp_core/base.py` + `packages/schemas/tool_results.py` on COO-Agent:

- A tool is an `MCPTool` (subclass `BaseTool`) with:
  - `spec: ToolSpec{name, description, input_schema, side_effect(READ/WRITE), required_permission, version}`
  - `async invoke(args, ctx: ToolContext) -> ToolResult[T]` (provided by `BaseTool`;
    you implement `async _run(args, ctx) -> T`).
- `ToolContext{caller_id, caller_role, request_id, trace_id, idempotency_key, deadline, metadata}`
  — identity/authority/tracing come from **here**, not from a `sender_id` argument.
- `ToolResult[T]{ok, tool, value: T, error: ErrorInfo, meta: ResultMeta}` — a
  success/failure envelope; `ResultMeta{call_id, started_at, completed_at, duration_ms, attempts}`
  is attached automatically for audit/replay.
- For chat, the payload type is already defined:
  `ChatToolResult = ToolResult[MessageReceipt]`, where
  `MessageReceipt{message_id, channel, delivered_to: list[str], sent_at}`.

---

## What to build (once unblocked)

A thin adapter module, e.g. `services/internal_chat/mcp/chat_tools.py`, with one
`BaseTool` per operation, each delegating to `chat_store`.

### 1. Send message (WRITE)

```python
from mcp_core import BaseTool, ToolSpec, SideEffect, ToolContext
from schemas.tool_results import MessageReceipt
from services.internal_chat import chat_store


class SendChatMessageTool(BaseTool):
    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="chat.send",
            description="Post a message to a channel you belong to.",
            side_effect=SideEffect.WRITE,
            required_permission="chat:post",
            input_schema={"type": "object", "required": ["channel", "body"],
                          "properties": {"channel": {"type": "string"},
                                         "body": {"type": "string"},
                                         "source": {"type": "string"}}},
        )

    async def _run(self, args, ctx: ToolContext) -> MessageReceipt:
        channel = args["channel"]
        if not chat_store.is_member(channel, ctx.caller_id):
            raise MCPError("not a member", ...)          # -> ToolResult.failure
        mid = chat_store.post(channel, ctx.caller_id, args["body"],
                              args.get("source", "internal"))
        m = chat_store.get_message(mid)
        return MessageReceipt(
            message_id=m["id"],
            channel=m["channel_id"],
            delivered_to=[x["agent_id"] for x in chat_store.get_members(channel)],
            sent_at=m["created_at"],
        )
```

### 2. Read channel (READ)

`mcp_core` / `schemas` do **not** yet define a channel-history payload type.
Before building the read tool, agree a `ChannelHistory` schema (a list of a
`ChatMessage` model: `message_id, sender, body, trust_label, mentions, sent_at`)
and add it to `packages/schemas`. Then a `ReadChannelTool(BaseTool)` returns
`ToolResult[ChannelHistory]`, delegating to `chat_store.get_messages(channel, since)`
after an `is_member` check.

### Field mapping (chat_store → MessageReceipt)

| chat_store field | mcp_core field |
|------------------|----------------|
| `id`             | `message_id`   |
| `channel_id`     | `channel`      |
| `created_at`     | `sent_at`      |
| (members list)   | `delivered_to` |

### Identity / authz

- `sender_id` argument is **dropped** — identity comes from `ctx.caller_id`.
- Keep the `is_member` check; on failure raise `MCPError` so `BaseTool` returns a
  `ToolResult.failure` (never raise across the tool boundary).
- `ResultMeta` (timing, call_id) is added by `BaseTool` — do not build it yourself.

### Transport

Register the tools in a `LocalMCPClient` (in-process) for the current single-process
setup. Swapping to a remote transport later needs **no** change to the tools —
that is the whole point of the `MCPClient` abstraction.

---

## What does NOT change

- `services/internal_chat/chat_store.py` — untouched (the backend).
- `services/internal_chat/tools/*` — the existing `agentkit` tools stay for
  agentkit-based agents (e.g. the employee).
- `services/employee/tools/internal_chat_client.py` — the employee keeps its
  simple in-process client; only the **shared, cross-agent** door is `mcp_core`.
- `services/coordinator/*` — activation is independent of the tool contract.

> Rule of thumb: **one backend, one shared contract.** Do not add a new adapter
> per agent — if another agent wants a different shape, they conform to the shared
> contract (or the shared contract is extended for everyone).

---

## Definition of Done (later)

- [ ] `packages/mcp_core` + `packages/schemas` available on the working branch.
- [ ] Team agreed `mcp_core` is the shared tool contract; two `agentkit`s reconciled.
- [ ] `SendChatMessageTool` returns `ToolResult[MessageReceipt]`; membership enforced;
      failures come back as `ToolResult.failure`, not exceptions.
- [ ] `ChannelHistory` schema agreed; `ReadChannelTool` returns it.
- [ ] Tools registered in a `LocalMCPClient`; COO can call chat through it.
- [ ] `chat_store` and the existing agentkit tools/employee client unchanged.

## Cross-reference

- Backend + usage: [`services/internal_chat/README.md`](../services/internal_chat/README.md)
- Activation layer: `services/coordinator/`
- Reproducibility follow-up: [`internal_chat_reproducibility_leftover.md`](./internal_chat_reproducibility_leftover.md)
