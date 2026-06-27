"""Crisis / incident domain models.

Represents the operational crisis the internal org reacts to (the HappyTuna
salmonella inject and any future event). The COO agent reads a :class:`Crisis`
to assess impact and drive its response workflow; it never sees hidden ground
truth, only the signals that have surfaced through the world's systems.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field

from .base import ActorRef, SchemaModel, Severity, new_id, utcnow


class CrisisCategory(str, Enum):
    """High-level classification used to select the right response playbook."""

    FOOD_SAFETY = "FOOD_SAFETY"
    PRODUCT_QUALITY = "PRODUCT_QUALITY"
    SUPPLY_CHAIN = "SUPPLY_CHAIN"
    OPERATIONAL = "OPERATIONAL"
    REPUTATION = "REPUTATION"
    REGULATORY = "REGULATORY"
    OTHER = "OTHER"


class CrisisStage(str, Enum):
    """Lifecycle stage of the crisis as the org works through it.

    Ordered from first detection to post-incident review, mirroring standard
    crisis-management phases.
    """

    DETECTED = "DETECTED"
    ASSESSING = "ASSESSING"
    RESPONDING = "RESPONDING"
    CONTAINED = "CONTAINED"
    RESOLVED = "RESOLVED"
    POST_REVIEW = "POST_REVIEW"


class AffectedScope(SchemaModel):
    """What part of the operation a crisis touches.

    Frozen value object: a scope snapshot is descriptive and is replaced rather
    than mutated as understanding improves.
    """

    model_config = SchemaModel.model_config | {"frozen": True}

    production_lines: list[str] = Field(default_factory=list)
    skus: list[str] = Field(default_factory=list)
    batches: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    estimated_units: int | None = Field(default=None, ge=0)


class CrisisSignal(SchemaModel):
    """A single inbound trigger/observation that feeds a crisis.

    Signals arrive through world systems (quality lab, employee report, support
    ticket) and are appended to the crisis as evidence of how it unfolded.
    """

    id: str = Field(default_factory=lambda: new_id("signal"))
    source_system: str
    reported_by: ActorRef | None = None
    description: str
    detected_at: datetime = Field(default_factory=utcnow)
    raw: dict = Field(default_factory=dict)


class Crisis(SchemaModel):
    """The aggregate the COO agent reasons about during an incident.

    Mutable entity: ``stage``, ``severity``, ``scope`` and ``signals`` evolve as
    the situation develops. Every change is expected to be emitted as an audit
    event by the orchestration layer.
    """

    id: str = Field(default_factory=lambda: new_id("crisis"))
    title: str
    category: CrisisCategory = CrisisCategory.OTHER
    severity: Severity = Severity.MODERATE
    stage: CrisisStage = CrisisStage.DETECTED
    scope: AffectedScope = Field(default_factory=AffectedScope)
    summary: str | None = None
    signals: list[CrisisSignal] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    opened_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    def add_signal(self, signal: CrisisSignal) -> None:
        """Append a new observation and bump the update timestamp."""
        self.signals.append(signal)
        self.updated_at = utcnow()
