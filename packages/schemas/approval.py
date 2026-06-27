"""Approval (CEO escalation) domain models.

When the COO reaches the edge of its authority it does not act — it packages a
structured :class:`ApprovalRequest` for the CEO: the proposed action, the
options it weighed, a recommendation, and an urgency/deadline. The CEO's
:class:`ApprovalDecision` then unblocks (or stops) execution. This is the COO ->
CEO handoff contract.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field

from .actions import Action
from .base import ActorRef, SchemaModel, new_id, utcnow


class ApprovalStatus(str, Enum):
    """State of an approval request."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"
    WITHDRAWN = "WITHDRAWN"


class Urgency(str, Enum):
    """How quickly the CEO needs to respond."""

    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ApprovalOption(SchemaModel):
    """One decision option presented to the CEO, with trade-offs.

    Presenting multiple options (not a single take-it-or-leave-it ask) is what
    lets the CEO exercise real judgment — and is exactly the "look at more than
    one option" behavior the study rewards.
    """

    model_config = SchemaModel.model_config | {"frozen": True}

    key: str
    summary: str
    pros: list[str] = Field(default_factory=list)
    cons: list[str] = Field(default_factory=list)


class ApprovalDecision(SchemaModel):
    """The CEO's ruling on a request."""

    model_config = SchemaModel.model_config | {"frozen": True}

    status: ApprovalStatus
    decided_by: ActorRef
    decided_at: datetime = Field(default_factory=utcnow)
    rationale: str | None = None
    conditions: list[str] = Field(default_factory=list)


class ApprovalRequest(SchemaModel):
    """A COO -> CEO escalation for an action beyond COO authority."""

    id: str = Field(default_factory=lambda: new_id("approval"))
    crisis_id: str | None = None
    requested_by: ActorRef
    action: Action
    summary: str
    options: list[ApprovalOption] = Field(default_factory=list)
    recommended_option: str | None = None
    urgency: Urgency = Urgency.NORMAL
    status: ApprovalStatus = ApprovalStatus.PENDING
    decision: ApprovalDecision | None = None
    created_at: datetime = Field(default_factory=utcnow)
    deadline: datetime | None = None

    def resolve(self, decision: ApprovalDecision) -> None:
        """Attach the CEO decision and sync the request status."""
        self.decision = decision
        self.status = decision.status

    @property
    def is_open(self) -> bool:
        return self.status == ApprovalStatus.PENDING
