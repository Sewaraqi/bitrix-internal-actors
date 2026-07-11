"""MCP Resilience Harness.

Composes the three protection layers into one entry point the Tools layer wraps
every call in, in this nesting order (outermost first)::

    circuit breaker  ->  retry(backoff)  ->  timeout  ->  actual tool call

Rationale for the order:
- **timeout** is innermost, so *each* attempt gets its own deadline.
- **retry** sits above timeout, so a timed-out attempt (retryable) can be tried
  again with backoff.
- **circuit breaker** is outermost, so repeated end-to-end failures trip the
  circuit and later calls short-circuit without spending time or retries.

Everything operates on :class:`~mcp_core.result.ToolResult` values (never raised
exceptions), so failures stay as structured, auditable data.

Typical use::

    from mcp_core.resilience import ResilientExecutor, ResiliencePolicy

    executor = ResilientExecutor(ResiliencePolicy())
    result = await executor.call(lambda: client.call_tool(name, args, ctx),
                                 tool_name=name)
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..result import ToolResult
from .circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerRegistry,
    CircuitState,
)
from .retry import RetryPolicy, ToolCall, call_with_retry, Sleeper
from .timeout import call_with_timeout


class ResiliencePolicy(BaseModel):
    """Bundled resilience configuration (mirrors ``ResilienceSettings``)."""

    model_config = {"frozen": True}

    timeout_seconds: float = Field(default=10.0, gt=0.0)
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    breaker_failure_threshold: int = Field(default=5, ge=1)
    breaker_reset_timeout_seconds: float = Field(default=30.0, gt=0.0)
    breaker_half_open_max_calls: int = Field(default=1, ge=1)


class ResilientExecutor:
    """Applies timeout + retry + circuit breaker to tool calls.

    One executor is shared across tools; it keeps a per-tool circuit breaker via
    an internal :class:`CircuitBreakerRegistry`, so tool failures are isolated.

    Args:
        policy: resilience tuning; defaults are production-safe.
        sleep: injectable async sleep for deterministic retry tests.
    """

    def __init__(self, policy: ResiliencePolicy | None = None, *, sleep: Sleeper | None = None) -> None:
        self._policy = policy or ResiliencePolicy()
        self._sleep = sleep
        self._breakers = CircuitBreakerRegistry(
            failure_threshold=self._policy.breaker_failure_threshold,
            reset_timeout_seconds=self._policy.breaker_reset_timeout_seconds,
            half_open_max_calls=self._policy.breaker_half_open_max_calls,
        )

    @property
    def policy(self) -> ResiliencePolicy:
        return self._policy

    def breaker_state(self, tool_name: str) -> CircuitState:
        """Expose a tool's breaker state (for observability / health checks)."""
        return self._breakers.get(tool_name).state

    async def call(self, call: ToolCall, *, tool_name: str) -> ToolResult[Any]:
        """Run ``call`` through the full resilience stack."""
        breaker = self._breakers.get(tool_name)

        async def _retrying() -> ToolResult[Any]:
            return await call_with_retry(
                lambda: call_with_timeout(
                    call, self._policy.timeout_seconds, tool_name=tool_name
                ),
                self._policy.retry,
                tool_name=tool_name,
                sleep=self._sleep,
            )

        return await breaker.call(_retrying, tool_name=tool_name)


def policy_from_settings(settings: Any) -> ResiliencePolicy:
    """Build a :class:`ResiliencePolicy` from a ``ResilienceSettings`` object.

    Accepts any object exposing the ``ResilienceSettings`` fields (duck-typed to
    avoid a hard dependency from ``packages`` up into the service config).
    """
    return ResiliencePolicy(
        timeout_seconds=settings.timeout_seconds,
        retry=RetryPolicy(
            max_retries=settings.max_retries,
            base_delay_seconds=settings.retry_base_delay_seconds,
            max_delay_seconds=settings.retry_max_delay_seconds,
            jitter=settings.retry_jitter,
        ),
        breaker_failure_threshold=settings.breaker_failure_threshold,
        breaker_reset_timeout_seconds=settings.breaker_reset_timeout_seconds,
        breaker_half_open_max_calls=settings.breaker_half_open_max_calls,
    )


__all__ = [
    "ResiliencePolicy",
    "ResilientExecutor",
    "policy_from_settings",
    "RetryPolicy",
    "call_with_retry",
    "call_with_timeout",
    "CircuitBreaker",
    "CircuitBreakerRegistry",
    "CircuitState",
    "ToolCall",
    "Sleeper",
]
