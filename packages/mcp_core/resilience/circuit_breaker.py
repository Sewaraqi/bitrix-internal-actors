"""Circuit breaker for tool calls.

Stops hammering a backing system that is clearly down. After
``failure_threshold`` consecutive failures the circuit *opens* and calls
short-circuit immediately with a :class:`~mcp_core.errors.ToolUnavailableError`
(no request is sent). After ``reset_timeout_seconds`` the circuit goes
*half-open* and admits a limited number of trial calls: one success closes it,
one failure re-opens it.

Design notes:
- Operates on :class:`~mcp_core.result.ToolResult` (a failed result counts as a
  failure); the wrapped call is expected never to raise.
- State transitions are guarded by an ``asyncio.Lock`` so concurrent tool calls
  cannot corrupt the counters.
- The monotonic ``clock`` is injectable for deterministic tests.
- :class:`CircuitBreakerRegistry` hands out one breaker per tool name so a flaky
  Inventory tool never trips the breaker for a healthy QA tool.
"""

from __future__ import annotations

import asyncio
import time
from enum import Enum
from typing import Any, Awaitable, Callable

from ..errors import ToolUnavailableError
from ..result import ToolResult

ToolCall = Callable[[], Awaitable[ToolResult[Any]]]
Clock = Callable[[], float]


class CircuitState(str, Enum):
    """Lifecycle states of a circuit breaker."""

    CLOSED = "CLOSED"  # normal: calls pass through
    OPEN = "OPEN"  # tripped: calls short-circuit
    HALF_OPEN = "HALF_OPEN"  # probing: limited trial calls allowed


class CircuitBreaker:
    """Single-tool circuit breaker.

    Parameters mirror :class:`ResilienceSettings`. ``name`` is used in the
    synthesized failure result and in log/audit context.
    """

    def __init__(
        self,
        *,
        name: str = "tool",
        failure_threshold: int = 5,
        reset_timeout_seconds: float = 30.0,
        half_open_max_calls: int = 1,
        clock: Clock = time.monotonic,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if reset_timeout_seconds <= 0:
            raise ValueError("reset_timeout_seconds must be positive")
        if half_open_max_calls < 1:
            raise ValueError("half_open_max_calls must be >= 1")

        self._name = name
        self._failure_threshold = failure_threshold
        self._reset_timeout = reset_timeout_seconds
        self._half_open_max_calls = half_open_max_calls
        self._clock = clock

        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at: float | None = None
        self._half_open_calls = 0
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        return self._state

    async def call(self, call: ToolCall, *, tool_name: str | None = None) -> ToolResult[Any]:
        """Run ``call`` unless the circuit is open; update state from the result."""
        name = tool_name or self._name

        if not await self._allow_request():
            error = ToolUnavailableError(
                f"Circuit for '{name}' is open; refusing call",
                details={"tool": name, "state": self._state.value},
            )
            return ToolResult.from_exception(name, error)

        result = await call()

        if result.ok:
            await self._on_success()
        else:
            await self._on_failure()
        return result

    async def _allow_request(self) -> bool:
        async with self._lock:
            if self._state is CircuitState.OPEN:
                if self._opened_at is not None and (
                    self._clock() - self._opened_at >= self._reset_timeout
                ):
                    self._state = CircuitState.HALF_OPEN
                    self._half_open_calls = 0
                else:
                    return False

            if self._state is CircuitState.HALF_OPEN:
                if self._half_open_calls >= self._half_open_max_calls:
                    return False
                self._half_open_calls += 1

            return True

    async def _on_success(self) -> None:
        async with self._lock:
            self._consecutive_failures = 0
            self._half_open_calls = 0
            self._opened_at = None
            self._state = CircuitState.CLOSED

    async def _on_failure(self) -> None:
        async with self._lock:
            self._consecutive_failures += 1
            if self._state is CircuitState.HALF_OPEN:
                self._trip()
            elif self._consecutive_failures >= self._failure_threshold:
                self._trip()

    def _trip(self) -> None:
        self._state = CircuitState.OPEN
        self._opened_at = self._clock()
        self._half_open_calls = 0


class CircuitBreakerRegistry:
    """Lazily creates and shares one :class:`CircuitBreaker` per tool name."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        reset_timeout_seconds: float = 30.0,
        half_open_max_calls: int = 1,
        clock: Clock = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._reset_timeout = reset_timeout_seconds
        self._half_open_max_calls = half_open_max_calls
        self._clock = clock
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, tool_name: str) -> CircuitBreaker:
        breaker = self._breakers.get(tool_name)
        if breaker is None:
            breaker = CircuitBreaker(
                name=tool_name,
                failure_threshold=self._failure_threshold,
                reset_timeout_seconds=self._reset_timeout,
                half_open_max_calls=self._half_open_max_calls,
                clock=self._clock,
            )
            self._breakers[tool_name] = breaker
        return breaker
