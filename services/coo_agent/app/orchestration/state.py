"""Internal COO workflow state.

This state is private to the COO orchestration runtime. It must not be exposed
as the organization's shared IncidentState contract.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from enum import Enum

from pydantic import Field, model_validator

from packages.schemas.base import SchemaModel, new_id, utcnow


class WorkflowStep(str, Enum):
    INTAKE = "INTAKE"
    SNAPSHOT = "SNAPSHOT"
    CLASSIFICATION = "CLASSIFICATION"
    PLANNING = "PLANNING"
    INVESTIGATION = "INVESTIGATION"
    EVIDENCE_REVIEW = "EVIDENCE_REVIEW"
    RISK_ASSESSMENT = "RISK_ASSESSMENT"
    COORDINATION = "COORDINATION"
    EXECUTION = "EXECUTION"
    MONITORING = "MONITORING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class RuntimeBudgetState(SchemaModel):
    """Bounded runtime resources for one COO execution."""

    model_config = SchemaModel.model_config | {"frozen": True}

    token_limit: int = Field(default=20_000, ge=1)
    tokens_used: int = Field(default=0, ge=0)

    max_planning_iterations: int = Field(default=3, ge=1)
    planning_iterations: int = Field(default=0, ge=0)

    max_tool_calls: int = Field(default=20, ge=1)
    tool_calls_used: int = Field(default=0, ge=0)

    deadline_at: datetime = Field(
        default_factory=lambda: utcnow() + timedelta(seconds=30)
    )

    @model_validator(mode="after")
    def validate_budget(self) -> RuntimeBudgetState:
        if self.tokens_used > self.token_limit:
            raise ValueError("tokens_used exceeds token_limit")

        if self.planning_iterations > self.max_planning_iterations:
            raise ValueError(
                "planning_iterations exceeds max_planning_iterations"
            )

        if self.tool_calls_used > self.max_tool_calls:
            raise ValueError("tool_calls_used exceeds max_tool_calls")

        return self

    @property
    def seconds_remaining(self) -> float:
        return max(
            0.0,
            (self.deadline_at - utcnow()).total_seconds(),
        )

    @property
    def exhausted(self) -> bool:
        return (
            self.tokens_used >= self.token_limit
            or self.planning_iterations >= self.max_planning_iterations
            or self.tool_calls_used >= self.max_tool_calls
            or self.seconds_remaining <= 0
        )

    def consume_tokens(self, amount: int) -> RuntimeBudgetState:
        if amount < 0:
            raise ValueError("token amount must be non-negative")

        return self._replace(tokens_used=self.tokens_used + amount)

    def record_tool_calls(self, amount: int = 1) -> RuntimeBudgetState:
        if amount < 0:
            raise ValueError("tool-call amount must be non-negative")

        return self._replace(
            tool_calls_used=self.tool_calls_used + amount
        )

    def next_planning_iteration(self) -> RuntimeBudgetState:
        return self._replace(
            planning_iterations=self.planning_iterations + 1
        )

    def _replace(self, **updates: object) -> RuntimeBudgetState:
        payload = self.model_dump(mode="python")
        payload.update(updates)

        return type(self).model_validate(payload)


class COOWorkflowState(SchemaModel):
    """Private state of one COO orchestration run."""

    model_config = SchemaModel.model_config | {"frozen": True}

    run_id: str = Field(default_factory=lambda: new_id("run"))
    trace_id: str = Field(default_factory=lambda: new_id("trace"))

    incident_id: str
    snapshot_id: str | None = None

    current_step: WorkflowStep = WorkflowStep.INTAKE
    selected_playbook_id: str | None = None

    planning_iteration: int = Field(default=0, ge=0)
    plan_version: int = Field(default=0, ge=0)

    selected_tools: tuple[str, ...] = Field(default_factory=tuple)

    decision_confidence_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
    )

    pending_replan: bool = False
    replan_reason: str | None = Field(default=None, max_length=2_000)

    budget: RuntimeBudgetState = Field(
        default_factory=RuntimeBudgetState
    )

    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    def advance(self, step: WorkflowStep) -> COOWorkflowState:
        return self._replace(current_step=step)

    def with_snapshot(self, snapshot_id: str) -> COOWorkflowState:
        normalized = snapshot_id.strip()

        if not normalized:
            raise ValueError("snapshot_id must not be empty")

        return self._replace(snapshot_id=normalized)

    def with_selected_tools(
        self,
        tool_names: tuple[str, ...],
    ) -> COOWorkflowState:
        normalized = tuple(
            sorted(
                {
                    tool_name.strip()
                    for tool_name in tool_names
                    if tool_name.strip()
                }
            )
        )

        return self._replace(selected_tools=normalized)

    def request_replan(self, reason: str) -> COOWorkflowState:
        normalized = reason.strip()

        if not normalized:
            raise ValueError("replan reason must not be empty")

        return self._replace(
            pending_replan=True,
            replan_reason=normalized,
        )

    def clear_replan(self) -> COOWorkflowState:
        return self._replace(
            pending_replan=False,
            replan_reason=None,
        )

    def _replace(self, **updates: object) -> COOWorkflowState:
        payload = self.model_dump(mode="python")
        payload.update(updates)
        payload["updated_at"] = utcnow()

        return type(self).model_validate(payload)