"""Concurrency-safe incident-state repository."""

from __future__ import annotations

import asyncio

from packages.schemas.incident import IncidentState


class IncidentNotFoundError(KeyError):
    """Raised when an incident does not exist."""


class IncidentVersionConflictError(RuntimeError):
    """Raised when an incident update is based on a stale version."""


class InMemoryIncidentStateStore:
    """In-process incident repository with optimistic concurrency."""

    def __init__(self) -> None:
        self._states: dict[str, IncidentState] = {}
        self._lock = asyncio.Lock()

    async def create(self, state: IncidentState) -> None:
        async with self._lock:
            if state.incident_id in self._states:
                raise ValueError(
                    f"incident already exists: {state.incident_id}"
                )

            self._states[state.incident_id] = state

    async def read(self, incident_id: str) -> IncidentState:
        async with self._lock:
            try:
                return self._states[incident_id]
            except KeyError as exc:
                raise IncidentNotFoundError(incident_id) from exc

    async def compare_and_set(
        self,
        *,
        expected_version: int,
        new_state: IncidentState,
    ) -> None:
        async with self._lock:
            current = self._states.get(new_state.incident_id)

            if current is None:
                raise IncidentNotFoundError(new_state.incident_id)

            if current.version != expected_version:
                raise IncidentVersionConflictError(
                    "incident version conflict: "
                    f"expected={expected_version}, "
                    f"actual={current.version}"
                )

            if new_state.version != expected_version + 1:
                raise ValueError(
                    "new_state.version must equal expected_version + 1"
                )

            self._states[new_state.incident_id] = new_state