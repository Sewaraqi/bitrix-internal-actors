# `observability` — Logging, Metrics, Tracing, Cost

## What this section is about
Cross-cutting instrumentation that makes the COO Agent's behavior **auditable
and explainable**. Dependency-free and in-process, so it works everywhere and is
easy to assert on in tests.

## Files

| File | What it does / for what |
|------|--------------------------|
| `logging.py` | Structured JSON logging. `configure_logging()`, `get_logger()`, and `bind(logger, **context)` to attach correlation fields (`incident_id`, `trace_id`) to every line. |
| `metrics.py` | `MetricsRegistry` — counters, gauges, histograms keyed by name + labels; `snapshot()` returns plain data. Module-level helpers (`increment`, `observe`, `set_gauge`) use a default registry. |
| `tracing.py` | `Tracer.span(name, **attrs)` — builds a nested execution-span tree (the "execution trace"); `root().to_dict()` serializes it for the audit log. Injectable clock. |
| `cost.py` | `CostTracker` — records token/dollar cost per component and reports `total_cost()` / `by_component()` (the "cost tree"). `estimate_cost()` + `DEFAULT_PRICING`. |
| `__init__.py` | Public surface for the whole layer. |

## What we did
- Built JSON logging with context binding, an in-process metrics registry, a
  nested tracer, and a per-component cost tracker.
- Kept everything backend-free (no OpenTelemetry required) so tests are light;
  adapters can be added later.

## Input / Output / Exceptions
- **Input:** log messages + context; metric names/values; span names; cost records.
- **Output:** JSON log lines; metric snapshots; a trace tree dict; cost totals.
- **Exceptions:** none in normal use.
