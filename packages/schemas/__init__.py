"""Shared Pydantic schemas for the internal-org agents.

This package is the single import surface for the domain vocabulary shared by
the COO, CEO, Audit, Employee, Internal Chat, and Staff Portal services.

It contains data contracts only. Runtime behavior, persistence, MCP calls,
state collection, and orchestration belong to their respective infrastructure
and service packages.

Layering (low -> high):
    base
        -> crisis / evidence / actions / world_state
        -> snapshot / incident / risk / approval / tool_results

Dependency rules:
- ``base`` imports no sibling schema modules.
- ``world_state`` depends only on ``base``.
- ``snapshot`` depends on ``base`` and ``world_state``.
- ``incident`` depends only on ``base``.
- Runtime packages may import schemas, but schemas must never import runtime
  packages such as ``packages.worldstate`` or COO service modules.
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
from .incident import IncidentState, IncidentWorkflowStage
from .risk import RiskAssessment, RiskCategory, RiskFactor
from .snapshot import (
    MissingSource,
    SnapshotConflict,
    SnapshotSourceVersion,
    SnapshotStatus,
    WorldSnapshot,
)
from .tool_results import (
    AnnouncementReceipt,
    AuditAck,
    AuditToolResult,
    BatchTraceResult,
    BatchTraceToolResult,
    ChannelHistory,
    ChannelHistoryResult,
    ChatMessage,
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
from .world_state import (
    InventoryItem,
    OperationalFact,
    ProductionLineStatus,
    SourceHealth,
    SourceMetadata,
    SystemAvailability,
    WorldStateFragment,
    WorldStatePayload,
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
    # incident
    "IncidentState",
    "IncidentWorkflowStage",
    # world state
    "SourceHealth",
    "SourceMetadata",
    "ProductionLineStatus",
    "InventoryItem",
    "SystemAvailability",
    "OperationalFact",
    "WorldStateFragment",
    "WorldStatePayload",
    # snapshot
    "SnapshotStatus",
    "MissingSource",
    "SnapshotSourceVersion",
    "SnapshotConflict",
    "WorldSnapshot",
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
    # tool results
    "MessageReceipt",
    "ChatMessage",
    "ChannelHistory",
    "ChannelHistoryResult",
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