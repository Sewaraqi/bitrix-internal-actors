"""Immutable world-snapshot contracts."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from enum import Enum

from pydantic import Field, field_validator, model_validator

from .base import SchemaModel, new_id, utcnow
from .world_state import WorldStatePayload


class SnapshotStatus(str, Enum):
    """Overall result of a world-state capture operation."""

    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    DEGRADED = "DEGRADED"
    FAILED = "FAILED"


class MissingSource(SchemaModel):
    """Structured description of a source unavailable during capture."""

    model_config = SchemaModel.model_config | {"frozen": True}

    source: str = Field(min_length=1, max_length=128)
    reason: str = Field(min_length=1, max_length=2_000)
    error_code: str | None = Field(default=None, max_length=128)


class SnapshotSourceVersion(SchemaModel):
    """Version information for one source included in a snapshot."""

    model_config = SchemaModel.model_config | {"frozen": True}

    source: str = Field(min_length=1, max_length=128)
    source_version: str | None = Field(default=None, max_length=128)
    observed_at: datetime


class SnapshotConflict(SchemaModel):
    """Conflict detected while merging data from multiple collectors."""

    model_config = SchemaModel.model_config | {"frozen": True}

    entity_type: str
    entity_id: str
    source_names: tuple[str, ...]
    selected_source: str
    resolution: str


class WorldSnapshot(SchemaModel):
    """Immutable and integrity-verifiable incident world snapshot."""

    model_config = SchemaModel.model_config | {"frozen": True}

    snapshot_id: str = Field(default_factory=lambda: new_id("snapshot"))
    incident_id: str = Field(min_length=1, max_length=256)

    state_version: int = Field(ge=0)
    status: SnapshotStatus

    capture_started_at: datetime
    capture_completed_at: datetime
    captured_at: datetime = Field(default_factory=utcnow)

    captured_data: WorldStatePayload

    missing_sources: tuple[MissingSource, ...] = Field(
        default_factory=tuple
    )
    stale_sources: tuple[str, ...] = Field(default_factory=tuple)
    source_versions: tuple[SnapshotSourceVersion, ...] = Field(
        default_factory=tuple
    )
    conflicts: tuple[SnapshotConflict, ...] = Field(default_factory=tuple)

    content_hash: str = Field(min_length=64, max_length=64)

    @field_validator("incident_id")
    @classmethod
    def normalize_incident_id(cls, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise ValueError("incident_id must not be empty")

        return normalized

    @model_validator(mode="after")
    def validate_capture_window(self) -> WorldSnapshot:
        if self.capture_completed_at < self.capture_started_at:
            raise ValueError(
                "capture_completed_at cannot be earlier than "
                "capture_started_at"
            )

        if not self.verify_integrity():
            raise ValueError("snapshot content_hash does not match its content")

        return self

    @property
    def consistency_window_ms(self) -> float:
        return round(
            (
                self.capture_completed_at - self.capture_started_at
            ).total_seconds()
            * 1_000,
            3,
        )

    @classmethod
    def create(
        cls,
        *,
        incident_id: str,
        state_version: int,
        status: SnapshotStatus,
        capture_started_at: datetime,
        capture_completed_at: datetime,
        captured_data: WorldStatePayload,
        missing_sources: tuple[MissingSource, ...] = (),
        stale_sources: tuple[str, ...] = (),
        source_versions: tuple[SnapshotSourceVersion, ...] = (),
        conflicts: tuple[SnapshotConflict, ...] = (),
    ) -> WorldSnapshot:
        snapshot_id = new_id("snapshot")
        captured_at = utcnow()

        content_hash = cls.compute_content_hash(
            snapshot_id=snapshot_id,
            incident_id=incident_id,
            state_version=state_version,
            status=status,
            capture_started_at=capture_started_at,
            capture_completed_at=capture_completed_at,
            captured_at=captured_at,
            captured_data=captured_data,
            missing_sources=missing_sources,
            stale_sources=stale_sources,
            source_versions=source_versions,
            conflicts=conflicts,
        )

        return cls(
            snapshot_id=snapshot_id,
            incident_id=incident_id,
            state_version=state_version,
            status=status,
            capture_started_at=capture_started_at,
            capture_completed_at=capture_completed_at,
            captured_at=captured_at,
            captured_data=captured_data,
            missing_sources=missing_sources,
            stale_sources=stale_sources,
            source_versions=source_versions,
            conflicts=conflicts,
            content_hash=content_hash,
        )

    def verify_integrity(self) -> bool:
        expected_hash = self.compute_content_hash(
            snapshot_id=self.snapshot_id,
            incident_id=self.incident_id,
            state_version=self.state_version,
            status=self.status,
            capture_started_at=self.capture_started_at,
            capture_completed_at=self.capture_completed_at,
            captured_at=self.captured_at,
            captured_data=self.captured_data,
            missing_sources=self.missing_sources,
            stale_sources=self.stale_sources,
            source_versions=self.source_versions,
            conflicts=self.conflicts,
        )

        return expected_hash == self.content_hash

    @staticmethod
    def compute_content_hash(**payload: object) -> str:
        serialized = json.dumps(
            {
                key: (
                    value.model_dump(mode="json")
                    if isinstance(value, SchemaModel)
                    else [
                        item.model_dump(mode="json")
                        if isinstance(item, SchemaModel)
                        else item
                        for item in value
                    ]
                    if isinstance(value, tuple)
                    else value.value
                    if isinstance(value, Enum)
                    else value.isoformat()
                    if isinstance(value, datetime)
                    else value
                )
                for key, value in payload.items()
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()