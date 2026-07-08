"""Shared Pydantic schemas for the internal-org agents (Sprint 2).

Single import surface for the domain vocabulary every service speaks: crises,
evidence, risk, actions, approvals, and tool-result payloads. Built on
``mcp_core`` (for the result envelope) but otherwise dependency-light.

Layering (low -> high):
    base -> crisis / evidence / actions -> risk / approval / tool_results
"""

from __future__ import annotations

from .actions import (
    CEO_ONLY_ACTIONS,
    Action,
    ActionStatus,
    ActionType,
    AuthorityLevel,
    Directive,
    default_authority,
)
from .approval import (
    ApprovalDecision,
    ApprovalOption,
    ApprovalRequest,
    ApprovalStatus,
    Urgency,
)
from .base import ActorRef, SchemaModel, Severity, new_id, utcnow
from .crisis import (
    AffectedScope,
    Crisis,
    CrisisCategory,
    CrisisEvent,
    CrisisRoute,
    CrisisSignal,
    CrisisStage,
    EventSourceType,
    RoutingDecision,
)
from .evidence import (
    EvidenceBundle,
    EvidenceItem,
    EvidenceType,
    Provenance,
    ProvenanceStep,
)
from .risk import RiskAssessment, RiskCategory, RiskFactor
from .tool_results import (
    AnnouncementReceipt,
    AuditAck,
    AuditToolResult,
    BatchTraceResult,
    BatchTraceToolResult,
    ChatToolResult,
    InventorySnapshot,
    InventoryToolResult,
    LabReport,
    LabTestOutcome,
    LabToolResult,
    MessageReceipt,
    PortalToolResult,
    StatusSnapshot,
    StatusToolResult,
)

__all__ = [
    # base
    "SchemaModel",
    "Severity",
    "ActorRef",
    "new_id",
    "utcnow",
    # crisis
    "Crisis",
    "CrisisCategory",
    "CrisisStage",
    "CrisisSignal",
    "CrisisEvent",
    "CrisisRoute",
    "EventSourceType",
    "RoutingDecision",
    "AffectedScope",
    # evidence
    "EvidenceItem",
    "EvidenceBundle",
    "EvidenceType",
    "Provenance",
    "ProvenanceStep",
    # risk
    "RiskAssessment",
    "RiskFactor",
    "RiskCategory",
    # actions
    "Action",
    "ActionType",
    "ActionStatus",
    "AuthorityLevel",
    "Directive",
    "CEO_ONLY_ACTIONS",
    "default_authority",
    # approval
    "ApprovalRequest",
    "ApprovalDecision",
    "ApprovalOption",
    "ApprovalStatus",
    "Urgency",
    # tool_results
    "MessageReceipt",
    "AnnouncementReceipt",
    "AuditAck",
    "LabReport",
    "LabTestOutcome",
    "StatusSnapshot",
    "InventorySnapshot",
    "BatchTraceResult",
    "ChatToolResult",
    "PortalToolResult",
    "AuditToolResult",
    "LabToolResult",
    "StatusToolResult",
    "InventoryToolResult",
    "BatchTraceToolResult",
]
