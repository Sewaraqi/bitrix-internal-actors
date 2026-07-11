"""Concurrency-safe in-memory world-state repository.

The interface can later be implemented using Redis, PostgreSQL, Kafka-backed
materialized views, or another durable store without changing consumers.
"""

from __future__ import annotations

import asyncio
from typing import Protocol

from packages.schemas.world_state import WorldStatePayload


class VersionConflictError(RuntimeError):
    """Raised when optimistic concurrency detects a stale writer."""


class WorldStateStore(Protocol):
    async def read(self) -> WorldStatePayload:
        """Read the current world state."""

    async def compare_and_set(
        self,
        *,
        expected_version: int,
        new_state: WorldStatePayload,
    ) -> None:
        """Atomically replace state only when the version matches."""


class InMemoryWorldStateStore:
    """In-process implementation intended for development and unit tests."""

    def __init__(
        self,
        initial_state: WorldStatePayload | None = None,
    ) -> None:
        self._state = initial_state or WorldStatePayload()
        self._lock = asyncio.Lock()

    async def read(self) -> WorldStatePayload:
        async with self._lock:
            return self._state

    async def compare_and_set(
        self,
        *,
        expected_version: int,
        new_state: WorldStatePayload,
    ) -> None:
        async with self._lock:
            if self._state.state_version != expected_version:
                raise VersionConflictError(
                    "world-state version conflict: "
                    f"expected={expected_version}, "
                    f"actual={self._state.state_version}"
                )

            if new_state.state_version != expected_version + 1:
                raise ValueError(
                    "new_state.state_version must equal "
                    "expected_version + 1"
                )

            self._state = new_state