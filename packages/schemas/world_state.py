"""Typed enterprise world-state contracts.

This module contains data contracts only. It does not fetch data, persist
state, call MCP tools, or make business decisions.

Design goals:
- Strongly typed operational state.
- Explicit source health and freshness.
- Timezone-aware timestamps.
- Immutable nested models.
- Deterministic serialization for snapshots and audit replay.
- No unstructured dictionaries for safety-critical organizational state.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field, field_validator, model_validator

from .base import SchemaModel, new_id, utcnow


class SourceHealth(str, Enum):
    """Availability and quality of an organizational data source."""

    HEALTHY = "HEALTHY"
    PARTIAL = "PARTIAL"
    STALE = "STALE"
    UNAVAILABLE = "UNAVAILABLE"


class SourceMetadata(SchemaModel):
    """Infrastructure metadata attached to state collected from one source."""

    model_config = SchemaModel.model_config | {"frozen": True}

    source_name: str = Field(min_length=1, max_length=128)
    health: SourceHealth = SourceHealth.HEALTHY

    observed_at: datetime = Field(default_factory=utcnow)
    fetched_at: datetime = Field(default_factory=utcnow)

    source_version: str | None = Field(default=None, max_length=128)
    latency_ms: float | None = Field(default=None, ge=0.0)

    error_code: str | None = Field(default=None, max_length=128)
    error_message: str | None = Field(default=None, max_length=2_000)

    @field_validator("source_name")
    @classmethod
    def normalize_source_name(cls, value: str) -> str:
        normalized = value.strip().lower()

        if not normalized:
            raise ValueError("source_name must not be empty")

        return normalized

    @field_validator("observed_at", "fetched_at")
    @classmethod
    def require_timezone_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must be timezone-aware")

        return value

    @model_validator(mode="after")
    def validate_source_health(self) -> SourceMetadata:
        if (
            self.health is SourceHealth.UNAVAILABLE
            and not self.error_message
        ):
            raise ValueError(
                "an unavailable source must include an error_message"
            )

        if self.fetched_at < self.observed_at:
            raise ValueError(
                "fetched_at cannot be earlier than observed_at"
            )

        return self

    def is_stale(
        self,
        *,
        max_age_seconds: float,
        now: datetime | None = None,
    ) -> bool:
        """Return whether the observation is older than the accepted window."""
        if max_age_seconds < 0:
            raise ValueError("max_age_seconds must be non-negative")

        reference_time = now or utcnow()
        age_seconds = (reference_time - self.observed_at).total_seconds()

        return age_seconds > max_age_seconds


class ProductionLineStatus(SchemaModel):
    """Latest known operational state of a production line."""

    model_config = SchemaModel.model_config | {"frozen": True}

    line_id: str = Field(min_length=1, max_length=128)
    is_active: bool

    current_product: str | None = Field(default=None, max_length=256)
    temperature_celsius: float | None = None
    throughput_pct: float | None = Field(default=None, ge=0.0, le=100.0)

    line_version: int = Field(default=0, ge=0)
    metadata: SourceMetadata

    @field_validator("line_id")
    @classmethod
    def normalize_line_id(cls, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise ValueError("line_id must not be empty")

        return normalized


class InventoryItem(SchemaModel):
    """Latest known state of one inventory item or material lot."""

    model_config = SchemaModel.model_config | {"frozen": True}

    sku: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=256)

    quantity: float = Field(ge=0.0)
    unit: str = Field(min_length=1, max_length=32)
    warehouse_id: str = Field(min_length=1, max_length=128)

    is_blocked: bool = False
    item_version: int = Field(default=0, ge=0)

    metadata: SourceMetadata

    @field_validator("sku", "unit", "warehouse_id")
    @classmethod
    def normalize_identifier(cls, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise ValueError("identifier must not be empty")

        return normalized


class SystemAvailability(SchemaModel):
    """Point-in-time health of an enterprise system."""

    model_config = SchemaModel.model_config | {"frozen": True}

    system_name: str = Field(min_length=1, max_length=128)
    available: bool
    metadata: SourceMetadata

    @field_validator("system_name")
    @classmethod
    def normalize_system_name(cls, value: str) -> str:
        normalized = value.strip().lower()

        if not normalized:
            raise ValueError("system_name must not be empty")

        return normalized


class OperationalFact(SchemaModel):
    """Grounded operational fact included in the shared world state."""

    model_config = SchemaModel.model_config | {"frozen": True}

    fact_id: str = Field(default_factory=lambda: new_id("fact"))
    statement: str = Field(min_length=1, max_length=4_000)

    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence_ids: tuple[str, ...] = Field(default_factory=tuple)

    metadata: SourceMetadata


class WorldStateFragment(SchemaModel):
    """Typed fragment returned by one world-state collector.

    A collector may return production lines, inventory, system status,
    operational facts, or any combination of these.
    """

    model_config = SchemaModel.model_config | {"frozen": True}

    metadata: SourceMetadata

    production_lines: tuple[ProductionLineStatus, ...] = Field(
        default_factory=tuple
    )
    inventory_items: tuple[InventoryItem, ...] = Field(
        default_factory=tuple
    )
    systems: tuple[SystemAvailability, ...] = Field(
        default_factory=tuple
    )
    operational_facts: tuple[OperationalFact, ...] = Field(
        default_factory=tuple
    )


class WorldStatePayload(SchemaModel):
    """Versioned typed view of the latest known organizational state."""

    model_config = SchemaModel.model_config | {"frozen": True}

    state_id: str = Field(default_factory=lambda: new_id("world"))
    state_version: int = Field(default=0, ge=0)

    production_lines: tuple[ProductionLineStatus, ...] = Field(
        default_factory=tuple
    )
    inventory_items: tuple[InventoryItem, ...] = Field(
        default_factory=tuple
    )
    systems: tuple[SystemAvailability, ...] = Field(
        default_factory=tuple
    )
    known_operational_facts: tuple[OperationalFact, ...] = Field(
        default_factory=tuple
    )

    updated_at: datetime = Field(default_factory=utcnow)

    @field_validator("updated_at")
    @classmethod
    def require_timezone_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("updated_at must be timezone-aware")

        return value

    @model_validator(mode="after")
    def validate_unique_entities(self) -> WorldStatePayload:
        self._require_unique(
            values=(item.line_id for item in self.production_lines),
            entity_name="production line",
        )
        self._require_unique(
            values=(item.sku for item in self.inventory_items),
            entity_name="inventory item",
        )
        self._require_unique(
            values=(item.system_name for item in self.systems),
            entity_name="system",
        )
        self._require_unique(
            values=(item.fact_id for item in self.known_operational_facts),
            entity_name="operational fact",
        )

        return self

    @staticmethod
    def _require_unique(
        *,
        values: object,
        entity_name: str,
    ) -> None:
        materialized = tuple(values)  # type: ignore[arg-type]

        if len(materialized) != len(set(materialized)):
            raise ValueError(
                f"duplicate {entity_name} identifiers are not allowed"
            )

    def get_production_line(
        self,
        line_id: str,
    ) -> ProductionLineStatus | None:
        normalized = line_id.strip()

        return next(
            (
                line
                for line in self.production_lines
                if line.line_id == normalized
            ),
            None,
        )

    def get_inventory_item(self, sku: str) -> InventoryItem | None:
        normalized = sku.strip()

        return next(
            (
                item
                for item in self.inventory_items
                if item.sku == normalized
            ),
            None,
        )

    def get_system(
        self,
        system_name: str,
    ) -> SystemAvailability | None:
        normalized = system_name.strip().lower()

        return next(
            (
                system
                for system in self.systems
                if system.system_name == normalized
            ),
            None,
        )