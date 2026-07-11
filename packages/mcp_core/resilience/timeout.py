"""Timeout protection for tool calls.

Wraps an async call that yields a :class:`~mcp_core.result.ToolResult` and
enforces a deadline. On expiry it *does not* raise across the boundary; it
returns a failed ``ToolResult`` carrying a :class:`~mcp_core.errors.ToolTimeoutError`
(``retryable=True``), so the retry and circuit-breaker layers can react to it
uniformly and the audit log records a structured timeout.

Interface:
    ``call``    - zero-arg coroutine returning ``ToolResult``.
    ``timeout_seconds`` - positive deadline in seconds.
    ``tool_name`` - name stamped onto a synthesized failure result.

Raises:
    ``ValueError`` if ``timeout_seconds`` is not positive (a config error, not a
    runtime tool failure).
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from ..errors import ToolTimeoutError
from ..result import ToolResult

ToolCall = Callable[[], Awaitable[ToolResult[Any]]]


async def call_with_timeout(
    call: ToolCall,
    timeout_seconds: float,
    *,
    tool_name: str,
) -> ToolResult[Any]:
    """Run ``call`` under a deadline, converting expiry into a failed result."""
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")

    try:
        return await asyncio.wait_for(call(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        error = ToolTimeoutError(
            f"Tool '{tool_name}' exceeded its {timeout_seconds:g}s deadline",
            details={"tool": tool_name, "timeout_seconds": timeout_seconds},
        )
        return ToolResult.from_exception(tool_name, error)
