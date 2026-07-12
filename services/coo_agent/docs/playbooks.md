cat > services/coo_agent/docs/playbooks.md <<'EOF'
# COO Agent Playbooks

## Purpose

Playbooks are predefined crisis response procedures. The COO Agent should not invent crisis handling from scratch. It should select and adapt a playbook based on the event type, severity, and available evidence.

## Example: Salmonella Crisis Playbook

1. Identify affected batch.
2. Create incident_id and state snapshot.
3. Check QA evidence.
4. Check production line status.
5. Check audit logs for overrides.
6. Trace inventory and shipments.
7. Estimate affected units.
8. Retrieve food safety SOPs through RAG.
9. Evaluate regulatory exposure.
10. Evaluate media risk.
11. Prepare recommended actions.
12. Require human approval before recall, shutdown, media statement, or regulator report.
13. Execute approved actions.
14. Monitor execution.
15. Log every decision and tool call.

## Example: Production Shutdown Playbook

1. Identify affected production line.
2. Check IoT and production system status.
3. Check maintenance records.
4. Estimate downtime and affected units.
5. Check inventory buffer.
6. Recommend mitigation plan.
7. Escalate if business continuity is at risk.

## Example: Media Crisis Playbook

1. Detect media signal.
2. Validate claim source.
3. Cross-check QA, Audit, and Production evidence.
4. Retrieve official communication policy.
5. Prepare internal summary.
6. Require approval before any public statement.
7. Monitor media escalation.
EOF