"""Boundary validation — reject malformed data before it enters the system.

The COO Agent must never act on data it hasn't validated. This module turns
untrusted external input (event dicts from the bus, tool arguments) into typed
``packages.schemas`` models, surfacing failures as structured, non-crashing
results rather than raw exceptions deep in the pipeline.

All domain schemas use ``extra='forbid'``, so unknown/typo fields are rejected
automatically; this module wraps that with a uniform outcome type and a couple
of convenience parsers.
"""

from __future__ import annotations

from typing import Any, Generic, Mapping, TypeVar

from pydantic import BaseModel, ValidationError

from schemas import CrisisEvent, SchemaModel

M = TypeVar("M", bound=BaseModel)


class ValidationOutcome(BaseModel, Generic[M]):
    """Result of validating raw data against a schema.

    Exactly one of ``model`` / ``errors`` is meaningful: on success ``ok`` is
    True and ``model`` is set; on failure ``ok`` is False and ``errors`` lists
    human-readable, location-tagged messages.
    """

    model_config = {"arbitrary_types_allowed": True}

    ok: bool
    model: M | None = None
    errors: list[str] = []


def _format_errors(exc: ValidationError) -> list[str]:
    messages: list[str] = []
    for err in exc.errors():
        location = ".".join(str(part) for part in err.get("loc", ())) or "<root>"
        messages.append(f"{location}: {err.get('msg', 'invalid')}")
    return messages


def try_validate(model_cls: type[M], data: Mapping[str, Any]) -> ValidationOutcome[M]:
    """Validate ``data`` against ``model_cls`` without raising."""
    try:
        model = model_cls.model_validate(dict(data))
    except ValidationError as exc:
        return ValidationOutcome(ok=False, model=None, errors=_format_errors(exc))
    return ValidationOutcome(ok=True, model=model, errors=[])


def validate(model_cls: type[M], data: Mapping[str, Any]) -> M:
    """Validate and return the model, raising :class:`ValueError` on failure."""
    outcome = try_validate(model_cls, data)
    if not outcome.ok or outcome.model is None:
        raise ValueError(f"invalid {model_cls.__name__}: {'; '.join(outcome.errors)}")
    return outcome.model


def try_validate_event(data: Mapping[str, Any]) -> ValidationOutcome[CrisisEvent]:
    """Validate an inbound event payload into a :class:`CrisisEvent`."""
    return try_validate(CrisisEvent, data)


def validate_event(data: Mapping[str, Any]) -> CrisisEvent:
    """Validate an inbound event, raising :class:`ValueError` on failure."""
    return validate(CrisisEvent, data)


__all__ = [
    "ValidationOutcome",
    "try_validate",
    "validate",
    "try_validate_event",
    "validate_event",
    "SchemaModel",
]
