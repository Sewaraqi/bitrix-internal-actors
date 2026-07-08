"""Unit tests for the MCP resilience harness (timeout / retry / breaker)."""

from __future__ import annotations

import itertools

from mcp_core import MCPError, ToolResult, ToolUnavailableError
from mcp_core.resilience import (
    CircuitState,
    ResiliencePolicy,
    ResilientExecutor,
    RetryPolicy,
)

from mocks.backends import run


async def _nosleep(_: float) -> None:
    return None


def _executor(**policy_kwargs) -> ResilientExecutor:
    policy = ResiliencePolicy(**policy_kwargs)
    return ResilientExecutor(policy, sleep=_nosleep)


def test_retryable_failure_is_retried_then_succeeds():
    calls = itertools.count()

    async def flaky() -> ToolResult:
        n = next(calls)
        if n < 2:
            return ToolResult.from_exception("qa", ToolUnavailableError("down"))
        return ToolResult.success("qa", {"ok": True})

    ex = _executor(retry=RetryPolicy(max_retries=3, base_delay_seconds=0.0))
    result = run(ex.call(flaky, tool_name="qa"))
    assert result.ok


def test_permanent_failure_is_not_retried():
    hits = itertools.count()

    async def perm() -> ToolResult:
        next(hits)
        return ToolResult.from_exception("qa", MCPError("bad", retryable=False))

    ex = _executor(retry=RetryPolicy(max_retries=5, base_delay_seconds=0.0))
    result = run(ex.call(perm, tool_name="qa"))
    assert result.failed
    assert next(hits) == 1  # exactly one invocation happened


def test_timeout_becomes_failed_result():
    import asyncio

    async def slow() -> ToolResult:
        await asyncio.sleep(0.5)
        return ToolResult.success("qa", 1)

    ex = _executor(timeout_seconds=0.05, retry=RetryPolicy(max_retries=0))
    result = run(ex.call(slow, tool_name="qa"))
    assert result.failed and result.error is not None
    assert result.error.code.value == "TIMEOUT"


def test_circuit_opens_after_threshold_and_short_circuits():
    async def dead() -> ToolResult:
        return ToolResult.from_exception("inv", ToolUnavailableError("down"))

    ex = _executor(retry=RetryPolicy(max_retries=0), breaker_failure_threshold=3)
    for _ in range(3):
        run(ex.call(dead, tool_name="inv"))
    assert ex.breaker_state("inv") is CircuitState.OPEN

    result = run(ex.call(dead, tool_name="inv"))
    assert result.failed and result.error.code.value == "UNAVAILABLE"


def test_backoff_is_capped_and_monotonic_without_jitter():
    policy = RetryPolicy(base_delay_seconds=1.0, max_delay_seconds=4.0, jitter=False)
    assert policy.backoff(1) == 1.0
    assert policy.backoff(2) == 2.0
    assert policy.backoff(3) == 4.0
    assert policy.backoff(4) == 4.0  # capped
