"""Observability — logging, metrics, tracing, and cost tracking.

Cross-cutting instrumentation the COO Agent uses to make its behavior auditable
and explainable:
- :mod:`logging` — structured, context-bindable JSON logs.
- :mod:`metrics` — in-process counters / gauges / histograms.
- :mod:`tracing` — nested execution-span trees.
- :mod:`cost` — per-component token/dollar cost tree.
"""

from __future__ import annotations

from .cost import CostEntry, CostTracker, DEFAULT_PRICING, estimate_cost
from .logging import JsonFormatter, bind, configure_logging, get_logger
from .metrics import (
    MetricsRegistry,
    get_registry,
    increment,
    observe,
    set_gauge,
)
from .tracing import Span, Tracer

__all__ = [
    # logging
    "configure_logging",
    "get_logger",
    "bind",
    "JsonFormatter",
    # metrics
    "MetricsRegistry",
    "get_registry",
    "increment",
    "set_gauge",
    "observe",
    # tracing
    "Tracer",
    "Span",
    # cost
    "CostTracker",
    "CostEntry",
    "estimate_cost",
    "DEFAULT_PRICING",
]
