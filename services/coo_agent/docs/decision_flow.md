cat > services/coo_agent/docs/decision_flow.md <<'EOF'
# COO Agent Decision Flow

## Decision Flow

Raw event enters the system through the Event Bus.

The Input Governance layer validates authorization, policy compliance, and input safety.

The Intake layer normalizes the raw input into a CrisisEvent and creates a State Snapshot.

The Classifier / Router decides whether the event belongs to the Fast Path or Crisis Path.

Fast Path is used for simple, low-risk events.

Crisis Path activates the full COO orchestration flow.

The COO Orchestrator selects a Playbook, creates a plan, validates the plan, and manages planning loops within runtime budget.

Dynamic Tool Pruning selects only the tools relevant to the crisis.

The Model / Complexity Router assigns the right model or deterministic tool based on task complexity.

Parallel MCP Investigation collects information from QA, Audit, Inventory, Production, Batch Traceability, Supply Chain, Media, Weather, RAG, and Math tools.

MCP Resilience protects tool calls using timeouts, retries, circuit breakers, and partial evidence mode.

Structured Evidence is collected with source, confidence, evidence_id, timestamp, and trace_id.

Evidence Manager ranks, compresses, deduplicates, and checks contradictions.

Risk Evaluator scores food safety, regulatory, media, operational, and financial risk.

Math Verification handles deterministic calculations.

Decision Review optimizes the action plan, performs reflection, assigns confidence, and checks runtime budget.

Human Approval is required for recall, shutdown, media statements, and regulatory reporting.

Action Executor performs only approved actions.

Execution Monitor verifies success or triggers rollback and re-planning.

Output Guardrails validate the final response.

Audit and Observability store the full decision trace.
EOF