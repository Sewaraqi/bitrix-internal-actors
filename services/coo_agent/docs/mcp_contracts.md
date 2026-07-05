cat > services/coo_agent/docs/mcp_contracts.md <<'EOF'
# MCP Contracts

## Purpose

MCP tools expose external systems to the COO Agent through a consistent interface.

Every MCP call must return structured data and must be protected by the MCP resilience layer.

## Required MCP Result Fields

Every MCP response should include:

- tool_name
- status
- evidence_id
- source
- timestamp
- confidence
- data
- error
- latency_ms
- trace_id

## Example MCPs

### QA MCP

Used for food safety reports, lab results, batch quality status, and contamination alerts.

### Audit MCP

Used for immutable logs, manual overrides, compliance evidence, and decision trace validation.

### Inventory MCP

Used for stock levels, affected units, warehouse location, and shipment status.

### Production MCP

Used for line status, machinery state, production batch, and downtime events.

### Batch Traceability MCP

Used for mapping batch IDs to production lines, shipment destinations, and affected lots.

### RAG Tool

Used for retrieving SOPs, recall procedures, regulatory documents, company policies, and past incident summaries.

## Resilience Requirements

Every MCP call should support:

- timeout
- retry
- circuit breaker
- partial evidence mode
- structured failure result
EOF