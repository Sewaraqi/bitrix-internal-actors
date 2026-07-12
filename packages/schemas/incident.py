"""Shared incident workflow contracts.

IncidentState is visible across organizational agents. It must not contain
private COO reasoning traces, prompts, or internal reflection details.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import Field, field_validator

from .base import SchemaModel, Severity, new_id, utcnow


class IncidentWorkflowStage(str, Enum):
    INTAKE = "INTAKE"
    SNAPSHOT = "SNAPSHOT"
    CLASSIFICATION = "CLASSIFICATION"
    PLANNING = "PLANNING"
    INVESTIGATION = "INVESTIGATION"
    EVIDENCE_REVIEW = "EVIDENCE_REVIEW"
    RISK_ASSESSMENT = "RISK_ASSESSMENT"
    COORDINATION = "COORDINATION"
    APPROVAL_PENDING = "APPROVAL_PENDING"
    EXECUTING = "EXECUTING"
    MONITORING = "MONITORING"
    REPLANNING = "REPLANNING"
    RESOLVED = "RESOLVED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


_TERMINAL_STAGES = {
    IncidentWorkflowStage.RESOLVED,
    IncidentWorkflowStage.FAILED,
    IncidentWorkflowStage.CANCELLED,
}

_ALLOWED_TRANSITIONS: dict[
    IncidentWorkflowStage,
    frozenset[IncidentWorkflowStage],
] = {
    IncidentWorkflowStage.INTAKE: frozenset({
        IncidentWorkflowStage.SNAPSHOT,
        IncidentWorkflowStage.FAILED,
        IncidentWorkflowStage.CANCELLED,
    }),
    IncidentWorkflowStage.SNAPSHOT: frozenset({
        IncidentWorkflowStage.CLASSIFICATION,
        IncidentWorkflowStage.FAILED,
        IncidentWorkflowStage.CANCELLED,
    }),
    IncidentWorkflowStage.CLASSIFICATION: frozenset({
        IncidentWorkflowStage.PLANNING,
        IncidentWorkflowStage.COORDINATION,
        IncidentWorkflowStage.FAILED,
        IncidentWorkflowStage.CANCELLED,
    }),
    IncidentWorkflowStage.PLANNING: frozenset({
        IncidentWorkflowStage.INVESTIGATION,
        IncidentWorkflowStage.COORDINATION,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.INVESTIGATION: frozenset({
        IncidentWorkflowStage.EVIDENCE_REVIEW,
        IncidentWorkflowStage.REPLANNING,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.EVIDENCE_REVIEW: frozenset({
        IncidentWorkflowStage.RISK_ASSESSMENT,
        IncidentWorkflowStage.REPLANNING,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.RISK_ASSESSMENT: frozenset({
        IncidentWorkflowStage.COORDINATION,
        IncidentWorkflowStage.APPROVAL_PENDING,
        IncidentWorkflowStage.REPLANNING,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.COORDINATION: frozenset({
        IncidentWorkflowStage.APPROVAL_PENDING,
        IncidentWorkflowStage.EXECUTING,
        IncidentWorkflowStage.REPLANNING,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.APPROVAL_PENDING: frozenset({
        IncidentWorkflowStage.EXECUTING,
        IncidentWorkflowStage.REPLANNING,
        IncidentWorkflowStage.CANCELLED,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.EXECUTING: frozenset({
        IncidentWorkflowStage.MONITORING,
        IncidentWorkflowStage.REPLANNING,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.MONITORING: frozenset({
        IncidentWorkflowStage.RESOLVED,
        IncidentWorkflowStage.REPLANNING,
        IncidentWorkflowStage.FAILED,
    }),
    IncidentWorkflowStage.REPLANNING: frozenset({
        IncidentWorkflowStage.PLANNING,
        IncidentWorkflowStage.COORDINATION,
        IncidentWorkflowStage.FAILED,
        IncidentWorkflowStage.CANCELLED,
    }),
    IncidentWorkflowStage.RESOLVED: frozenset(),
    IncidentWorkflowStage.FAILED: frozenset(),
    IncidentWorkflowStage.CANCELLED: frozenset(),
}
class IncidentState(SchemaModel):
    """Immutable shared state of one organizational incident."""

    model_config = SchemaModel.model_config | {"frozen": True}

    incident_id: str = Field(default_factory=lambda: new_id("incident"))
    crisis_id: str | None = None

    version: int = Field(default=0, ge=0)
    workflow_stage: IncidentWorkflowStage = IncidentWorkflowStage.INTAKE

    severity: Severity = Severity.MODERATE
    selected_playbook_id: str | None = None
    current_snapshot_id: str | None = None

    evidence_ids: tuple[str, ...] = Field(default_factory=tuple)
    open_conflict_ids: tuple[str, ...] = Field(default_factory=tuple)
    approval_request_ids: tuple[str, ...] = Field(default_factory=tuple)
    action_ids: tuple[str, ...] = Field(default_factory=tuple)

    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    @field_validator(
        "evidence_ids",
        "open_conflict_ids",
        "approval_request_ids",
        "action_ids",
    )
    @classmethod
    def require_unique_ids(cls, values: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(value.strip() for value in values)

        if any(not value for value in normalized):
            raise ValueError("identifiers must not be empty")

        if len(normalized) != len(set(normalized)):
            raise ValueError("identifiers must be unique")

        return normalized

    @property
    def is_terminal(self) -> bool:
        return self.workflow_stage in _TERMINAL_STAGES

    def transition(self, target_stage: IncidentWorkflowStage) -> IncidentState:
        if target_stage == self.workflow_stage:
            return self

        allowed_targets = _ALLOWED_TRANSITIONS.get(self.workflow_stage, frozenset())

        if target_stage not in allowed_targets:
            raise ValueError(
                f"invalid incident transition: {self.workflow_stage.value} -> {target_stage.value}"
            )

        return self._next_version(workflow_stage=target_stage)
        
    def with_snapshot(self, snapshot_id: str) -> IncidentState:
        normalized = snapshot_id.strip()

        if not normalized:
            raise ValueError("snapshot_id must not be empty")

        if normalized == self.current_snapshot_id:
            return self

        return self._next_version(current_snapshot_id=normalized)

    def add_evidence_ids(
        self,
        *evidence_ids: str,
    ) -> IncidentState:
        return self._append_unique("evidence_ids", evidence_ids)

    def add_conflict_ids(
        self,
        *conflict_ids: str,
    ) -> IncidentState:
        return self._append_unique("open_conflict_ids", conflict_ids)

    def add_approval_request_ids(
        self,
        *approval_ids: str,
    ) -> IncidentState:
        return self._append_unique("approval_request_ids", approval_ids)

    def add_action_ids(self, *action_ids: str) -> IncidentState:
        return self._append_unique("action_ids", action_ids)

    def _append_unique(
        self,
        field_name: str,
        values: tuple[str, ...],
    ) -> IncidentState:
        normalized = tuple(value.strip() for value in values)

        if any(not value for value in normalized):
            raise ValueError("identifiers must not be empty")

        current = tuple(getattr(self, field_name))
        merged = tuple(dict.fromkeys((*current, *normalized)))

        if merged == current:
            return self

        return self._next_version(**{field_name: merged})

    def _next_version(self, **updates: object) -> IncidentState:
        payload = self.model_dump(mode="python")
        payload.update(updates)
        payload["version"] = self.version + 1
        payload["updated_at"] = utcnow()

        return type(self).model_validate(payload)