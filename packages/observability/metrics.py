"""Lightweight in-process metrics.

A dependency-free registry of counters, gauges, and histograms so the COO Agent
can record operational signals (tool calls, retries, breaker trips, evidence
counts, decision latency) without requiring a metrics backend. The snapshot is
plain data, easy to assert on in tests or export elsewhere later.

Metrics are keyed by name + sorted labels, so the same metric with different
label sets is tracked separately.
"""

from __future__ import annotations

from threading import Lock
from typing import Any


def _key(name: str, labels: dict[str, Any]) -> str:
    if not labels:
        return name
    rendered = ",".join(f"{k}={labels[k]}" for k in sorted(labels))
    return f"{name}{{{rendered}}}"


class MetricsRegistry:
    """Thread-safe registry of counters, gauges, and histograms."""

    def __init__(self) -> None:
        self._counters: dict[str, float] = {}
        self._gauges: dict[str, float] = {}
        self._histograms: dict[str, list[float]] = {}
        self._lock = Lock()

    def increment(self, name: str, value: float = 1.0, **labels: Any) -> None:
        key = _key(name, labels)
        with self._lock:
            self._counters[key] = self._counters.get(key, 0.0) + value

    def set_gauge(self, name: str, value: float, **labels: Any) -> None:
        with self._lock:
            self._gauges[_key(name, labels)] = value

    def observe(self, name: str, value: float, **labels: Any) -> None:
        key = _key(name, labels)
        with self._lock:
            self._histograms.setdefault(key, []).append(value)

    def snapshot(self) -> dict[str, Any]:
        """Return a plain-data copy of all metrics, with histogram summaries."""
        with self._lock:
            histograms = {
                key: self._summarize(values) for key, values in self._histograms.items()
            }
            return {
                "counters": dict(self._counters),
                "gauges": dict(self._gauges),
                "histograms": histograms,
            }

    @staticmethod
    def _summarize(values: list[float]) -> dict[str, float]:
        if not values:
            return {"count": 0, "sum": 0.0, "min": 0.0, "max": 0.0, "avg": 0.0}
        total = sum(values)
        return {
            "count": len(values),
            "sum": total,
            "min": min(values),
            "max": max(values),
            "avg": total / len(values),
        }

    def reset(self) -> None:
        with self._lock:
            self._counters.clear()
            self._gauges.clear()
            self._histograms.clear()


_default_registry = MetricsRegistry()


def get_registry() -> MetricsRegistry:
    """Return the process-wide default registry."""
    return _default_registry


def increment(name: str, value: float = 1.0, **labels: Any) -> None:
    _default_registry.increment(name, value, **labels)


def set_gauge(name: str, value: float, **labels: Any) -> None:
    _default_registry.set_gauge(name, value, **labels)


def observe(name: str, value: float, **labels: Any) -> None:
    _default_registry.observe(name, value, **labels)


__all__ = [
    "MetricsRegistry",
    "get_registry",
    "increment",
    "set_gauge",
    "observe",
]
