"""Reusable mocks, scenario backends, and test helpers for the COO Agent suite.

Centralizes the fixtures so tests never rebuild the world by hand. Backends
encode the specific edge cases from the project's scenario list (conflicting
evidence, tool timeout, tool unavailable, duplicate events, missing batch id).
"""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, TypeVar

from schemas import LabReport, LabTestOutcome, StatusSnapshot, new_id, utcnow
from app.tools import MockBackend, build_salmonella_backend

T = TypeVar("T")


def run(coro: Awaitable[T]) -> T:
    """Run a coroutine to completion (stand-in for a pytest-asyncio plugin)."""
    return asyncio.run(coro)  # type: ignore[arg-type]


def salmonella_backend() -> MockBackend:
    """Default HappyTuna Line-A salmonella scenario."""
    return build_salmonella_backend()


def timeout_backend(*, tool: str = "qa.get_lab_report", delay: float = 0.5) -> MockBackend:
    """Backend where one tool is slow enough to trip a short timeout."""
    backend = build_salmonella_backend()
    backend.latency_seconds[tool] = delay
    return backend


def unavailable_backend(*, tool: str = "inventory.get_snapshot") -> MockBackend:
    """Backend where one tool always fails (unavailable)."""
    backend = build_salmonella_backend()
    backend.fail_tools.add(tool)
    return backend


def negative_lab_backend() -> MockBackend:
    """Backend whose lab report is NEGATIVE (used to build a QA-vs-report conflict)."""
    backend = build_salmonella_backend()
    line = "LINE_A"
    backend.lab_reports[line] = LabReport(
        report_id=new_id("lab"),
        production_line=line,
        pathogen="Salmonella",
        outcome=LabTestOutcome.NEGATIVE,
        sampled_at=utcnow(),
        notes="Negative culture.",
    )
    return backend


__all__ = [
    "run",
    "salmonella_backend",
    "timeout_backend",
    "unavailable_backend",
    "negative_lab_backend",
]
