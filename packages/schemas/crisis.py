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

class EventSourceType(str, Enum):
    """Where an inbound event came from."""

    EMPLOYEE_AGENT = "EMPLOYEE_AGENT"
    CEO_AGENT = "CEO_AGENT"
    AUDIT = "AUDIT"
    QA = "QA"
    PRODUCTION = "PRODUCTION"
    INVENTORY = "INVENTORY"
    SUPPLY_CHAIN = "SUPPLY_CHAIN"
    STAFF_PORTAL = "STAFF_PORTAL"
    INTERNAL_CHAT = "INTERNAL_CHAT"
    MEDIA = "MEDIA"
    IOT = "IOT"
    SYSTEM = "SYSTEM"
    OTHER = "OTHER"


class CrisisRoute(str, Enum):
    """Routing decision for the COO Agent intake layer."""

    FAST_PATH = "FAST_PATH"
    CRISIS_PATH = "CRISIS_PATH"
    HUMAN_ESCALATION = "HUMAN_ESCALATION"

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

class CrisisEvent(SchemaModel):
    """Normalized event entering the COO Agent.

    This is the contract between the Event Bus, Intake layer, Classifier/Router,
    and COO Orchestrator. It represents an inbound signal before it becomes a
    fully managed Crisis aggregate.
    """

    id: str = Field(default_factory=lambda: new_id("event"))
    source_type: EventSourceType = EventSourceType.OTHER
    source_system: str
    reported_by: ActorRef | None = None

    title: str
    description: str
    category_hint: CrisisCategory = CrisisCategory.OTHER
    severity_hint: Severity = Severity.MODERATE

    event_time: datetime = Field(default_factory=utcnow)
    received_at: datetime = Field(default_factory=utcnow)

    correlation_id: str | None = None
    related_crisis_id: str | None = None

    raw_payload: dict = Field(default_factory=dict)
    metadata: dict = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)


class RoutingDecision(SchemaModel):
    """Classifier/router output for the COO intake pipeline."""

    route: CrisisRoute
    event_type: CrisisCategory = CrisisCategory.OTHER
    severity: Severity = Severity.MODERATE
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str
    requires_human_attention: bool = False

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
