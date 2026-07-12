cat > services/coo_agent/docs/architecture.md <<'EOF'
# COO Agent Architecture

## Overview

The COO Agent is designed as an Adaptive Executive Crisis Orchestrator. It is not a simple chatbot. It is a stateful, evidence-driven, safety-controlled agent that coordinates crisis response across internal systems, agents, and human decision makers.

## Runtime Architecture

The system is wrapped by an Agentic Runtime Harness. The harness supervises runtime behavior, budget usage, traces, timeouts, loop limits, and failure handling.

## Main Pipeline

1. Event Sources  
2. Event Bus  
3. Input Governance  
4. Crisis Intake + State Snapshot  
5. Classifier / Router  
6. Fast Path or Crisis Path  
7. COO Orchestrator  
8. Planning Loop  
9. Dynamic Tool Pruning  
10. Model / Complexity Router  
11. Parallel MCP Investigation  
12. MCP Resilience  
13. Structured Evidence  
14. Evidence Manager  
15. Conflict Loop  
16. Risk Evaluator  
17. Math / Tool Verification  
18. Decision Review  
19. Human Approval  
20. Action Executor  
21. Execution Monitor  
22. Output Guardrails  
23. Audit + Observability  
24. Response / Handoff

## Shared Packages

The `packages/` directory contains shared infrastructure used by multiple agents and services.

- `schemas/` defines shared Pydantic contracts.
- `mcp_core/` defines the MCP interface.
- `mcp_core/resilience/` protects tool calls with timeout, retry, and circuit breaker logic.
- `agent_runtime/` provides the runtime harness.
- `eventbus/` supports inter-service communication.
- `worldstate/` manages snapshots and incident state.
- `rag/` provides retrieval over internal knowledge.
- `observability/` provides logging, metrics, tracing, and cost tracking.
- `authz/` handles shared authorization logic.

## COO Service

The `services/coo_agent/` directory contains COO-specific business logic.

- `intake/` normalizes and routes events.
- `orchestration/` manages playbooks, state, planning, and reflection.
- `tools/` selects and invokes MCP tools.
- `evidence/` manages evidence, provenance, compression, and conflicts.
- `risk/` evaluates risk and validates calculations.
- `guardrails/` enforces input, output, authorization, and validation rules.
- `execution/` handles human approval, execution, monitoring, and rollback.
EOF