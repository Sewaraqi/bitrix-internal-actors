"""Parallel and failure-tolerant world snapshot engine."""

from __future__ import annotations

import asyncio
from typing import Protocol

from packages.schemas.base import utcnow
from packages.schemas.snapshot import (
    MissingSource,
    SnapshotConflict,
    SnapshotSourceVersion,
    SnapshotStatus,
    WorldSnapshot,
)
from packages.schemas.world_state import (
    InventoryItem,
    OperationalFact,
    ProductionLineStatus,
    SystemAvailability,
    WorldStateFragment,
    WorldStatePayload,
)


class WorldStateCollector(Protocol):
    """Contract implemented by MCP-backed organizational state collectors."""

    name: str

    async def collect(self) -> WorldStateFragment:
        """Collect a typed fragment of the organizational state."""


class SnapshotEngine:
    """Capture and merge state from multiple collectors in parallel."""

    def __init__(
        self,
        collectors: tuple[WorldStateCollector, ...],
        *,
        per_source_timeout_seconds: float = 3.0,
        stale_after_seconds: float = 300.0,
    ) -> None:
        if per_source_timeout_seconds <= 0:
            raise ValueError(
                "per_source_timeout_seconds must be positive"
            )

        if stale_after_seconds < 0:
            raise ValueError("stale_after_seconds must be non-negative")

        names = tuple(collector.name for collector in collectors)

        if len(names) != len(set(names)):
            raise ValueError("collector names must be unique")

        self._collectors = collectors
        self._timeout_seconds = per_source_timeout_seconds
        self._stale_after_seconds = stale_after_seconds

    async def capture_snapshot(
        self,
        *,
        incident_id: str,
        state_version: int,
    ) -> WorldSnapshot:
        started_at = utcnow()

        results = await asyncio.gather(
            *(
                self._collect_one(collector)
                for collector in self._collectors
            )
        )

        completed_at = utcnow()

        fragments: list[WorldStateFragment] = []
        missing_sources: list[MissingSource] = []

        for collector_name, fragment, error in results:
            if fragment is not None:
                fragments.append(fragment)
                continue

            # קריאה למתודת הנירמול החדשה והנקייה
            error_code, reason = self._describe_collector_error(error)

            missing_sources.append(
                MissingSource(
                    source=collector_name,
                    reason=reason,
                    error_code=error_code,
                )
            )

        (
            production_lines,
            inventory_items,
            systems,
            facts,
            conflicts,
        ) = self._merge_fragments(fragments)

        stale_sources = tuple(
            sorted(
                fragment.metadata.source_name
                for fragment in fragments
                if fragment.metadata.is_stale(
                    max_age_seconds=self._stale_after_seconds,
                    now=completed_at,
                )
            )
        )

        source_versions = tuple(
            SnapshotSourceVersion(
                source=fragment.metadata.source_name,
                source_version=fragment.metadata.source_version,
                observed_at=fragment.metadata.observed_at,
            )
            for fragment in sorted(
                fragments,
                key=lambda item: item.metadata.source_name,
            )
        )

        payload = WorldStatePayload(
            state_version=state_version,
            production_lines=production_lines,
            inventory_items=inventory_items,
            systems=systems,
            known_operational_facts=facts,
            updated_at=completed_at,
        )

        status = self._derive_status(
            successful_sources=len(fragments),
            missing_sources=len(missing_sources),
            stale_sources=len(stale_sources),
            conflicts=len(conflicts),
        )

        return WorldSnapshot.create(
            incident_id=incident_id,
            state_version=state_version,
            status=status,
            capture_started_at=started_at,
            capture_completed_at=completed_at,
            captured_data=payload,
            missing_sources=tuple(missing_sources),
            stale_sources=stale_sources,
            source_versions=source_versions,
            conflicts=conflicts,
        )

    async def _collect_one(
        self, collector: WorldStateCollector
    ) -> tuple[str, WorldStateFragment | None, Exception | None]: # 👈 תוקן מ-BaseException ל-Exception
        """ביצוע הפנייה המבודדת עם הגנת גבולות זמן (Timeout Boundary)."""
        try:
            fragment = await asyncio.wait_for(
                collector.collect(),
                timeout=self._timeout_seconds,
            )
            return collector.name, fragment, None
        except asyncio.CancelledError:
            raise
        except Exception as error: # 👈 תופס רק Exception, לכן ה-Type Hint תוקן בהתאם
            return collector.name, None, error

    @staticmethod
    def _describe_collector_error(error: Exception | None) -> tuple[str, str]:
        """Normalize collector failures into stable audit metadata.

        Some exceptions, especially timeout exceptions, have an empty textual
        representation. Every missing source must still receive a deterministic
        error code and a non-empty reason.
        """
        if error is None:
            return ("UNKNOWN_COLLECTOR_FAILURE", "unknown collector failure")

        if isinstance(error, (asyncio.TimeoutError, TimeoutError)):
            return ("COLLECTOR_TIMEOUT", "collector exceeded its configured timeout")

        # שימוש בשם המחלקה כגיבוי למניעת מחרוזת ריקה
        reason = str(error).strip() or type(error).__name__
        return type(error).__name__, reason

    @staticmethod
    def _derive_status(
        *,
        successful_sources: int,
        missing_sources: int,
        stale_sources: int,
        conflicts: int,
    ) -> SnapshotStatus:
        if successful_sources == 0:
            return SnapshotStatus.FAILED

        if missing_sources:
            return SnapshotStatus.PARTIAL

        if stale_sources or conflicts:
            return SnapshotStatus.DEGRADED

        return SnapshotStatus.COMPLETE

    @staticmethod
    def _merge_fragments(
        fragments: list[WorldStateFragment],
    ) -> tuple[
        tuple[ProductionLineStatus, ...],
        tuple[InventoryItem, ...],
        tuple[SystemAvailability, ...],
        tuple[OperationalFact, ...],
        tuple[SnapshotConflict, ...],
    ]:
        lines: dict[str, ProductionLineStatus] = {}
        inventory: dict[str, InventoryItem] = {}
        systems: dict[str, SystemAvailability] = {}
        facts: dict[str, OperationalFact] = {}
        conflicts: list[SnapshotConflict] = []

        def choose_latest(
            *,
            entity_type: str,
            entity_id: str,
            existing: object,
            candidate: object,
        ) -> object:
            existing_metadata = existing.metadata  # type: ignore[attr-defined]
            candidate_metadata = candidate.metadata  # type: ignore[attr-defined]

            existing_key = (
                existing_metadata.observed_at,
                existing_metadata.source_name,
            )
            candidate_key = (
                candidate_metadata.observed_at,
                candidate_metadata.source_name,
            )

            selected = candidate if candidate_key > existing_key else existing
            selected_metadata = selected.metadata  # type: ignore[attr-defined]

            conflicts.append(
                SnapshotConflict(
                    entity_type=entity_type,
                    entity_id=entity_id,
                    source_names=tuple(
                        sorted(
                            {
                                existing_metadata.source_name,
                                candidate_metadata.source_name,
                            }
                        )
                    ),
                    selected_source=selected_metadata.source_name,
                    resolution=(
                        "latest observed_at selected; lexical source order "
                        "used as deterministic tie-breaker"
                    ),
                )
            )

            return selected

        for fragment in fragments:
            for line in fragment.production_lines:
                existing = lines.get(line.line_id)
                lines[line.line_id] = (
                    line
                    if existing is None
                    else choose_latest(
                        entity_type="production_line",
                        entity_id=line.line_id,
                        existing=existing,
                        candidate=line,
                    )
                )  # type: ignore[assignment]

            for item in fragment.inventory_items:
                existing = inventory.get(item.sku)
                inventory[item.sku] = (
                    item
                    if existing is None
                    else choose_latest(
                        entity_type="inventory_item",
                        entity_id=item.sku,
                        existing=existing,
                        candidate=item,
                    )
                )  # type: ignore[assignment]

            for system in fragment.systems:
                existing = systems.get(system.system_name)
                systems[system.system_name] = (
                    system
                    if existing is None
                    else choose_latest(
                        entity_type="system",
                        entity_id=system.system_name,
                        existing=existing,
                        candidate=system,
                    )
                )  # type: ignore[assignment]

            for fact in fragment.operational_facts:
                existing = facts.get(fact.fact_id)
                facts[fact.fact_id] = (
                    fact
                    if existing is None
                    else choose_latest(
                        entity_type="operational_fact",
                        entity_id=fact.fact_id,
                        existing=existing,
                        candidate=fact,
                    )
                )  # type: ignore[assignment]

        return (
            tuple(lines[key] for key in sorted(lines)),
            tuple(inventory[key] for key in sorted(inventory)),
            tuple(systems[key] for key in sorted(systems)),
            tuple(facts[key] for key in sorted(facts)),
            tuple(conflicts),
        )