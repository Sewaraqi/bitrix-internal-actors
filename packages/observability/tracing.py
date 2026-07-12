"""Minimal execution tracing.

Builds a nested span tree describing how a crisis was handled — the "execution
trace" the architecture calls for — without pulling in a full tracing backend.
Spans capture a name, timing, attributes, status, and children, and serialize to
plain dicts that fold neatly into the audit log / cost tree.

Example::

    tracer = Tracer()
    with tracer.span("investigate", incident_id="c1") as s:
        with tracer.span("qa.get_lab_report"):
            ...
    trace = tracer.root().to_dict()
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

Clock = Callable[[], float]


@dataclass
class Span:
    """One timed unit of work; may contain child spans."""

    name: str
    start: float
    end: float | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    status: str = "OK"
    children: list["Span"] = field(default_factory=list)

    @property
    def duration_ms(self) -> float | None:
        if self.end is None:
            return None
        return round((self.end - self.start) * 1000.0, 3)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "attributes": dict(self.attributes),
            "children": [child.to_dict() for child in self.children],
        }


class Tracer:
    """Creates nested spans and assembles them into a trace tree.

    Not concurrency-safe across tasks by design — use one tracer per logical
    execution (one crisis run), matching how the runtime harness scopes work.
    """

    def __init__(self, clock: Clock = time.monotonic) -> None:
        self._clock = clock
        self._stack: list[Span] = []
        self._root: Span | None = None

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[Span]:
        span = Span(name=name, start=self._clock(), attributes=dict(attributes))
        if self._stack:
            self._stack[-1].children.append(span)
        elif self._root is None:
            self._root = span
        self._stack.append(span)
        try:
            yield span
        except Exception:
            span.status = "ERROR"
            raise
        finally:
            span.end = self._clock()
            self._stack.pop()

    def root(self) -> Span | None:
        """The top-level span of the trace (``None`` if nothing was traced)."""
        return self._root


__all__ = ["Span", "Tracer", "Clock"]
