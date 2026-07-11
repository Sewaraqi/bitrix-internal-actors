# `app/tools` — Tools Layer

## What this section is about
Safe, resilient integration with MCP tools. The COO Agent asks for the *right*
tool; it never needs to know how any tool works. Two rules are enforced here:
**every tool returns a typed schema object (never a raw `dict`)**, and **tools
contain no business logic** (they only fetch data — decisions live in the
orchestrator).

## Files

| File | What it does / for what |
|------|--------------------------|
| `mcp_clients.py` | The **mock MCP clients** so the agent runs without real services. `MockBackend` holds in-memory data + failure injection (`fail_tools`, `latency_seconds`). Seven `BaseTool` mocks: `qa.get_lab_report`, `production.get_status`, `inventory.get_snapshot`, `batch.trace`, `chat.send_message`, `portal.post_announcement`, `audit.append`. `build_salmonella_backend()` preloads the HappyTuna Line-A scenario. |
| `registry.py` | `ToolCatalog` (selection metadata: category, authority, relevance) and `ToolGateway` — the single call surface that wraps each call in the resilience harness and caches idempotent READ results. `build_default_catalog()` describes the mock tools. |
| `cache.py` | `TTLResultCache` (size-bounded, time-expiring LRU) + `make_cache_key()`. Only READ results are ever cached. |
| `selector.py` | `ToolSelector` + `SelectionContext` — **Dynamic Tool Selection** by crisis category, severity, playbook tools, and confidence (narrows when confident, broadens when unsure; READ-only until action phase). |
| `__init__.py` | `build_tool_stack()` wires client + catalog + resilient executor + cache + selector from `Settings`. |

## What we did
- Built the mock backend + tools returning typed payloads (`LabReport`, etc.).
- Built the resilient, cache-aware gateway and the dynamic selector.
- Validated end to end: typed payloads, cache hits surviving backend failure,
  narrow/broad selection, and structured validation errors.

## Input / Output / Exceptions
- **Input to `gateway.call`:** tool name, args mapping, `ToolContext` (identity/role).
- **Output:** `ToolResult[<typed payload>]`.
- **Exceptions:** none across the boundary — failures come back as
  `ToolResult.failed` with an `ErrorCode` (`VALIDATION`, `TIMEOUT`, `UNAVAILABLE`, ...).
