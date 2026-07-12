# `mcp_core/resilience` — MCP Resilience Harness

## What this section is about
Protects every tool call so the whole system never crashes because one tool is
slow or down. It wraps a call in three layers and always returns a structured
`ToolResult` (never raises for tool-level problems).

Nesting order (outermost first): **circuit breaker → retry(backoff) → timeout → tool call.**
- `timeout` is innermost so *each* attempt has its own deadline.
- `retry` sits above it so a timed-out (retryable) attempt can be retried.
- the `circuit breaker` is outermost so repeated failures short-circuit later calls.

## Files

| File | What it does / for what |
|------|--------------------------|
| `timeout.py` | `call_with_timeout(...)` — runs a call under a deadline; on expiry returns a failed `ToolResult` with a `ToolTimeoutError` (retryable). |
| `retry.py` | `RetryPolicy` + `call_with_retry(...)` — re-invokes only *retryable* failures with exponential, optionally-jittered, capped backoff. `sleep` is injectable so tests run instantly. |
| `circuit_breaker.py` | `CircuitBreaker` (CLOSED/OPEN/HALF_OPEN state machine) + `CircuitBreakerRegistry` (one breaker per tool). Monotonic `clock` injectable for tests. |
| `__init__.py` | `ResilientExecutor` (composes all three), `ResiliencePolicy`, and `policy_from_settings()`. |

## What we did
- Implemented all three protections operating purely on `ToolResult` data.
- Composed them into one `ResilientExecutor.call(call, tool_name=...)` entry point.
- Made timing/sleep/clock injectable for deterministic, fast unit tests.

## Input / Output / Exceptions
- **Input:** a zero-arg coroutine returning `ToolResult`, plus a `tool_name`.
- **Output:** always a `ToolResult` (success or structured failure).
- **Exceptions:** none across the boundary (config errors like a non-positive
  timeout raise `ValueError` at construction).
