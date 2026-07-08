# `app` — COO Agent Application

## What this section is about
`app` is the COO Agent service: the business logic that consumes the shared
`packages/` libraries to investigate a crisis, gather evidence, and stay safe.
This workstream owns the **support layers** the Orchestrator calls into.

The design goals throughout: modular, extensible, testable, safe, explainable,
evidence-based, and resilient. Enforced rules: all data flows through
`packages/schemas` (no free dicts), tools carry no business logic, no hardcoding
(config via `Settings`), no import cycles (each layer depends only on those
below), one responsibility per file.

## Sub-sections (each has its own README)

| Folder | Role | README |
|--------|------|--------|
| `config/` | Central `Settings` — no hardcoding | [config/README.md](config/README.md) |
| `tools/` | Safe, resilient MCP integration + dynamic selection | [tools/README.md](tools/README.md) |
| `evidence/` | Attributable, deduped, conflict-aware evidence | [evidence/README.md](evidence/README.md) |
| `guardrails/` | Validation, injection defense, output policy, authorization | [guardrails/README.md](guardrails/README.md) |
| `intake/` `orchestration/` `risk/` `execution/` | Orchestrator-side layers (other workstream) | — |

Shared libraries used by `app` (in `packages/`):
- `mcp_core` + `mcp_core/resilience` — tool contracts + timeout/retry/breaker.
- `schemas` — the domain vocabulary (crises, evidence, actions, approvals).
- `rag` — retrieval over internal knowledge (SOPs, policies).
- `observability` — logging, metrics, tracing, cost.

## Data flow (support layers)
```
event ──▶ guardrails.validation (reject malformed)
      ──▶ guardrails.input_policy (neutralize injection)
      ──▶ tools.selector (pick relevant tools)
      ──▶ tools.gateway (resilient + cached call) ──▶ ToolResult
      ──▶ evidence.provenance (map to EvidenceItem)
      ──▶ evidence.manager (dedup, rank, bundle)
      ──▶ evidence.conflict_resolver (detect → forward to Risk)
      ──▶ rag.retriever (relevant SOPs)
      ──▶ guardrails.authorization (role + human approval)
      ──▶ guardrails.output_policy (no leaks)  ──▶ response / handoff
observability wraps all of the above (logs, metrics, trace, cost).
```

## What we did
Built and tested all support layers end to end (**57 passed, 4 skipped**). See
[../docs/support_layers.md](../docs/support_layers.md) for the full interface
reference and [../tests/README.md](../tests/README.md) for how to run the suite.
