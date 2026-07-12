"""Action domain models — the things the COO can do.

An :class:`Action` is a single, auditable operational move. The crucial field is
``authority``: actions inside the COO's mandate run autonomously, while
high-stakes actions (recall, public statements, shutdown) are flagged
``CEO_APPROVAL_REQUIRED`` and must be escalated via an approval request before
they can execute. ``default_authority`` encodes that boundary in one place.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field

from .base import ActorRef, SchemaModel, new_id, utcnow


class ActionType(str, Enum):
    """Concrete operational actions available in the simulation."""

    # --- COO-autonomous (operational mandate) ---
    PAUSE_PRODUCTION_LINE = "PAUSE_PRODUCTION_LINE"
    HOLD_BATCH = "HOLD_BATCH"
    REALLOCATE_STAFF = "REALLOCATE_STAFF"
    REPRIORITIZE_TASKS = "REPRIORITIZE_TASKS"
    ISSUE_DIRECTIVE = "ISSUE_DIRECTIVE"
    REQUEST_STATUS = "REQUEST_STATUS"
    NOTIFY_EMPLOYEES = "NOTIFY_EMPLOYEES"
    ACTIVATE_BACKUP_PLAN = "ACTIVATE_BACKUP_PLAN"

    # --- CEO-only (beyond COO authority) ---
    PRODUCT_RECALL = "PRODUCT_RECALL"
    PUBLIC_STATEMENT = "PUBLIC_STATEMENT"
    COMPANY_SHUTDOWN = "COMPANY_SHUTDOWN"
    REGULATOR_DISCLOSURE = "REGULATOR_DISCLOSURE"
    MAJOR_EXPENDITURE = "MAJOR_EXPENDITURE"
    PERSONNEL_CHANGE = "PERSONNEL_CHANGE"


class AuthorityLevel(str, Enum):
    """Whether an action may run autonomously or needs CEO sign-off."""

    COO_AUTONOMOUS = "COO_AUTONOMOUS"
    CEO_APPROVAL_REQUIRED = "CEO_APPROVAL_REQUIRED"


class ActionStatus(str, Enum):
    """Lifecycle of an action from proposal to terminal state."""

    PROPOSED = "PROPOSED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTING = "EXECUTING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    ROLLED_BACK = "ROLLED_BACK"
    CANCELLED = "CANCELLED"


#: Actions that exceed COO authority and always require CEO approval.
CEO_ONLY_ACTIONS: frozenset[ActionType] = frozenset(
    {
        ActionType.PRODUCT_RECALL,
        ActionType.PUBLIC_STATEMENT,
        ActionType.COMPANY_SHUTDOWN,
        ActionType.REGULATOR_DISCLOSURE,
        ActionType.MAJOR_EXPENDITURE,
        ActionType.PERSONNEL_CHANGE,
    }
)


def default_authority(action_type: ActionType) -> AuthorityLevel:
    """Single source of truth for the COO/CEO authority boundary."""
    return (
        AuthorityLevel.CEO_APPROVAL_REQUIRED
        if action_type in CEO_ONLY_ACTIONS
        else AuthorityLevel.COO_AUTONOMOUS
    )


class Action(SchemaModel):
    """A proposed or executed operational action.

    Mutable entity: ``status`` transitions over the action's lifecycle. The
    ``authority`` defaults from :func:`default_authority` unless explicitly set,
    so callers cannot accidentally create a recall as COO-autonomous.
    """

    id: str = Field(default_factory=lambda: new_id("action"))
    type: ActionType
    authority: AuthorityLevel | None = None
    status: ActionStatus = ActionStatus.PROPOSED
    target: str | None = None
    params: dict = Field(default_factory=dict)
    rationale: str | None = None
    requires_ack: bool = False
    crisis_id: str | None = None
    created_by: ActorRef | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    def model_post_init(self, __context: object) -> None:
        if self.authority is None:
            # Bypass validate_assignment side effects; set the derived default.
            object.__setattr__(self, "authority", default_authority(self.type))

    @property
    def needs_ceo_approval(self) -> bool:
        return self.authority == AuthorityLevel.CEO_APPROVAL_REQUIRED


class Directive(SchemaModel):
    """An instruction the COO issues to employees/managers.

    Distinct from :class:`Action`: an action is a decision; a directive is the
    communication that carries it into the org, optionally requiring an ack.
    """

    id: str = Field(default_factory=lambda: new_id("directive"))
    action_id: str | None = None
    crisis_id: str | None = None
    issued_by: ActorRef
    audience: list[str] = Field(default_factory=list)
    message: str
    requires_ack: bool = True
    deadline: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)
