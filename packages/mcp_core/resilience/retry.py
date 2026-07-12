"""Retry-with-backoff for tool calls.

Re-invokes an async tool call while it keeps failing *and* the failure is
marked retryable (transient: timeout, unavailable, rate-limited). Permanent
failures (validation, authorization, conflict) are returned immediately — there
is no point retrying them.

Key properties:
- Operates on :class:`~mcp_core.result.ToolResult` data, never on exceptions, so
  it composes cleanly with the timeout and circuit-breaker layers.
- Exponential backoff with optional full jitter, capped at ``max_delay_seconds``.
- Stamps the final result's :class:`~mcp_core.result.ResultMeta` with the total
  ``attempts`` count for the audit trail.
- The ``sleep`` dependency is injectable so tests run instantly and
  deterministically (no real waiting, no wall-clock flakiness).

Interface:
    ``call``   - zero-arg coroutine returning ``ToolResult``.
    ``policy`` - :class:`RetryPolicy` tuning attempts and backoff.
    ``tool_name`` - used only for meta stamping / clarity.
"""

from __future__ import annotations

import random
from typing import Any, Awaitable, Callable

from pydantic import BaseModel, Field

from ..result import ToolResult

ToolCall = Callable[[], Awaitable[ToolResult[Any]]]
Sleeper = Callable[[float], Awaitable[None]]


class RetryPolicy(BaseModel):
    """Tuning for :func:`call_with_retry`.

    ``max_retries`` is the number of *additional* attempts after the first, so
    ``max_retries=2`` means up to 3 total invocations.
    """

    model_config = {"frozen": True}

    max_retries: int = Field(default=2, ge=0)
    base_delay_seconds: float = Field(default=0.2, ge=0.0)
    max_delay_seconds: float = Field(default=5.0, ge=0.0)
    jitter: bool = True

    def backoff(self, attempt: int) -> float:
        """Delay before the given retry ``attempt`` (1-based).

        Exponential (``base * 2**(attempt-1)``) capped at ``max_delay``; with
        ``jitter`` the delay is uniformly sampled from ``[0, computed]`` (full
        jitter) to avoid thundering-herd retries.
        """
        raw = self.base_delay_seconds * (2 ** max(0, attempt - 1))
        capped = min(raw, self.max_delay_seconds)
        if self.jitter and capped > 0:
            return random.uniform(0.0, capped)
        return capped


def _is_retryable(result: ToolResult[Any]) -> bool:
    return result.failed and result.error is not None and result.error.retryable


def _stamp_attempts(result: ToolResult[Any], attempts: int) -> ToolResult[Any]:
    """Record how many invocations it took, if the result carries meta."""
    if result.meta is None or attempts <= 1:
        return result
    return result.map_meta(result.meta.model_copy(update={"attempts": attempts}))


async def call_with_retry(
    call: ToolCall,
    policy: RetryPolicy,
    *,
    tool_name: str,
    sleep: Sleeper | None = None,
) -> ToolResult[Any]:
    """Invoke ``call`` up to ``policy.max_retries + 1`` times on retryable failures."""
    if sleep is None:  # local import keeps asyncio out of the module's import cost
        import asyncio

        sleep = asyncio.sleep

    attempt = 0
    while True:
        result = await call()
        attempt += 1
        if result.ok or not _is_retryable(result) or attempt > policy.max_retries:
            return _stamp_attempts(result, attempt)
        await sleep(policy.backoff(attempt))
