"""Risk assessment domain models.

Turns evidence about a crisis into a structured, explainable risk picture. Each
:class:`RiskFactor` scores a dimension as ``likelihood x impact`` with an
explicit rationale and links back to the evidence it relied on, so the
assessment is auditable rather than a black-box number.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field

from .base import ActorRef, SchemaModel, Severity, new_id, utcnow


class RiskCategory(str, Enum):
    """Dimensions of harm the COO weighs; ``SAFETY`` ranks first by policy."""

    SAFETY = "SAFETY"
    REGULATORY = "REGULATORY"
    FINANCIAL = "FINANCIAL"
    REPUTATION = "REPUTATION"
    OPERATIONAL = "OPERATIONAL"
    STRATEGIC = "STRATEGIC"


class RiskFactor(SchemaModel):
    """One scored risk dimension.

    Frozen value object — a factor is a measurement at a point in time; a new
    measurement is a new factor.
    """

    model_config = SchemaModel.model_config | {"frozen": True}

    category: RiskCategory
    likelihood: float = Field(ge=0.0, le=1.0)
    impact: float = Field(ge=0.0, le=1.0)
    rationale: str
    evidence_ids: list[str] = Field(default_factory=list)

    @property
    def score(self) -> float:
        """Composite score in ``[0, 1]`` = likelihood x impact.

        Derived on access (not stored) so it never goes stale and keeps the
        serialized audit payload to source facts only.
        """
        return round(self.likelihood * self.impact, 4)


class RiskAssessment(SchemaModel):
    """Aggregated risk view for a crisis at a moment in time."""

    id: str = Field(default_factory=lambda: new_id("risk"))
    crisis_id: str | None = None
    factors: list[RiskFactor] = Field(default_factory=list)
    level: Severity = Severity.MODERATE
    recommendation: str | None = None
    assessed_by: ActorRef | None = None
    assessed_at: datetime = Field(default_factory=utcnow)

    @property
    def overall_score(self) -> float:
        """Worst-case aggregation: the highest single-factor score.

        Safety crises are driven by the most severe credible factor, so a max
        (not an average) avoids diluting a critical risk with minor ones.
        """
        return max((f.score for f in self.factors), default=0.0)

    def top_factor(self) -> RiskFactor | None:
        """The dominant risk factor, useful for explanations and escalation."""
        return max(self.factors, key=lambda f: f.score, default=None)
