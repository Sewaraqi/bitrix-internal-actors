"""Glue between the coordinator and the employee agents.

The coordinator decides *who* to wake (see `services/coordinator`); this module
says *what waking an employee does* — run its cycle. The dependency points one
way only: employee -> coordinator. The coordinator never imports the employee;
it just calls the `activate` callback this module builds.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from packages.agentkit.tool_executor import ToolExecutor

from services.coordinator.events import ActivationEvent
from services.employee.agent.employee_agent import EmployeeAgent
from services.employee.domain.memory import EmployeeMemory
from services.employee.domain.perception import Perception
from services.employee.worker.cycle import run_cycle


@dataclass
class EmployeeRuntime:
    """Everything needed to run one employee's cycle.

    `memory` and `executor` are optional: without them the cycle still runs (no
    recall, no recording) — that keeps lightweight/test wiring simple. With them,
    the employee remembers what it did and its actions are recorded for replay.
    """

    agent: EmployeeAgent
    perception: Perception
    memory: EmployeeMemory | None = None
    executor: ToolExecutor | None = None

    def activate(self, event: ActivationEvent) -> str | None:
        return run_cycle(
            self.agent, self.perception, event,
            memory=self.memory, executor=self.executor,
        )


def make_activator(
    runtimes: dict[str, EmployeeRuntime],
) -> Callable[[str, ActivationEvent], None]:
    """Build the coordinator's `activate` callback from a set of employees.

    Activations for agent ids we don't run here (e.g. the COO) are ignored, so
    the same coordinator can drive several role services independently.
    """

    def activate(agent_id: str, event: ActivationEvent) -> None:
        runtime = runtimes.get(agent_id)
        if runtime is not None:
            runtime.activate(event)

    return activate
