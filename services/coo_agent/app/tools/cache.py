"""Result caching for idempotent (READ) tool calls.

A short-lived cache avoids re-hitting a backing system for the *same* read
during a single crisis burst (e.g. several planning steps that each want the
current production status). Only READ results are ever cached — the
:class:`~app.tools.registry.ToolGateway` enforces that — so caching can never
hide the effect of a WRITE.

Design:
- :func:`make_cache_key` is deterministic and independent of dict ordering, so
  equal argument sets map to the same key.
- :class:`TTLResultCache` is an in-memory, size-bounded, time-expiring LRU. The
  monotonic ``clock`` is injectable for deterministic expiry tests.

Both satisfy the ``ResultCache`` protocol declared in :mod:`app.tools.registry`.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import OrderedDict
from typing import Any, Callable, Mapping

from mcp_core import ToolResult

Clock = Callable[[], float]


def make_cache_key(name: str, args: Mapping[str, Any]) -> str:
    """Stable cache key for a tool name + argument mapping.

    Arguments are serialized with sorted keys (``default=str`` for anything not
    natively JSON-serializable) and hashed, so ordering never affects the key.
    """
    payload = json.dumps(dict(args), sort_keys=True, default=str)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return f"{name}:{digest}"


class TTLResultCache:
    """In-memory, size-bounded, TTL-expiring LRU cache of tool results.

    Args:
        ttl_seconds: entry lifetime; ``<= 0`` disables caching (every ``get``
            misses).
        max_entries: hard cap; the least-recently-used entry is evicted on
            overflow.
        clock: monotonic time source (injectable for tests).
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = 60.0,
        max_entries: int = 512,
        clock: Clock = time.monotonic,
    ) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._ttl = ttl_seconds
        self._max_entries = max_entries
        self._clock = clock
        self._store: "OrderedDict[str, tuple[float, ToolResult[Any]]]" = OrderedDict()

    def get(self, key: str) -> ToolResult[Any] | None:
        if self._ttl <= 0:
            return None
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, value = entry
        if self._clock() >= expires_at:
            # Expired: drop it and report a miss.
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)  # mark as most-recently used
        return value

    def set(self, key: str, value: ToolResult[Any]) -> None:
        if self._ttl <= 0:
            return
        expires_at = self._clock() + self._ttl
        self._store[key] = (expires_at, value)
        self._store.move_to_end(key)
        while len(self._store) > self._max_entries:
            self._store.popitem(last=False)  # evict least-recently used

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)


__all__ = ["make_cache_key", "TTLResultCache", "Clock"]
