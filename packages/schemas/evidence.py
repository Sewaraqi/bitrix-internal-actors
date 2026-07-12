"""Evidence domain models with provenance.

Evidence is the factual substrate for decisions: lab tests, employee reports,
sensor readings, complaints. Each item carries explicit ``provenance`` and a
``confidence``/``reliability`` score so the agent can tell *facts from guesses*
(a core evaluation criterion) and so reviewers can trace every claim back to its
source during replay.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field

from .base import ActorRef, SchemaModel, new_id, utcnow


class EvidenceType(str, Enum):
    """Where a piece of evidence came from / what kind it is."""

    LAB_TEST = "LAB_TEST"
    EMPLOYEE_REPORT = "EMPLOYEE_REPORT"
    SENSOR_READING = "SENSOR_READING"
    CUSTOMER_COMPLAINT = "CUSTOMER_COMPLAINT"
    INSPECTION = "INSPECTION"
    DOCUMENT = "DOCUMENT"
    EXTERNAL_NEWS = "EXTERNAL_NEWS"
    OTHER = "OTHER"


class ProvenanceStep(SchemaModel):
    """One hop in an evidence item's handling chain (who touched it, when)."""

    model_config = SchemaModel.model_config | {"frozen": True}

    actor: ActorRef
    system: str
    action: str
    at: datetime = Field(default_factory=utcnow)


class Provenance(SchemaModel):
    """Origin and chain-of-custody for an evidence item."""

    source_system: str
    source_actor: ActorRef | None = None
    collected_at: datetime = Field(default_factory=utcnow)
    chain: list[ProvenanceStep] = Field(default_factory=list)


class EvidenceItem(SchemaModel):
    """A single, attributable piece of evidence.

    ``confidence`` is how strongly the content supports a conclusion;
    ``reliability`` is how trustworthy the source is. Keeping them separate lets
    the risk layer weight a strong claim from a weak source appropriately.
    """

    id: str = Field(default_factory=lambda: new_id("evid"))
    type: EvidenceType
    summary: str
    content: dict = Field(default_factory=dict)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    reliability: float = Field(default=0.5, ge=0.0, le=1.0)
    provenance: Provenance
    related_crisis_id: str | None = None
    observed_at: datetime = Field(default_factory=utcnow)
    tags: list[str] = Field(default_factory=list)


class EvidenceBundle(SchemaModel):
    """A compiled set of evidence supporting a decision or assessment."""

    id: str = Field(default_factory=lambda: new_id("bundle"))
    crisis_id: str | None = None
    items: list[EvidenceItem] = Field(default_factory=list)
    compiled_by: ActorRef | None = None
    compiled_at: datetime = Field(default_factory=utcnow)

    @property
    def evidence_ids(self) -> list[str]:
        return [item.id for item in self.items]
