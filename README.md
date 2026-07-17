# bitrix-internal-actors

> Python multi-agent services simulating HappyTuna's internal org (COO, employees, internal chat,
> staff portal) with an immutable audit/replay log for reproducible AI-CEO crisis research.

This repository implements the **internal organization cluster** of the multi-agent
crisis-management research platform (BitriX world / HappyTuna case). It is **not** the research
subject — the CEO agent lives in a separate service and is the only agent under evaluation. This
repo produces the realistic, reproducible internal environment the CEO agent reacts to, plus the
audit trail researchers replay.

## Scope (what this repo owns)

| Component | Role |
|-----------|------|
| **COO agent** (`services/coo`) | Assesses operational impact, manages continuity, escalates beyond its authority, sends structured handoffs to the CEO. |
| **Employee agents** (`services/employees`) | Workforce personas (QA, production, plant manager, concerned, whistleblower). Report issues, escalate concerns. |
| **Internal Messaging** (`services/internal_messaging`) | Internal Messaging System — direct/group/incident chat + cross-channel activation firehose. REST `/api/*` + MCP `/mcp/chat`. |
| **Staff Portal** (`services/staff_portal`) | Employee Portal — announcements, morale/feedback indicators, directory. |
| **Audit** (`services/audit`) | Immutable event log + deterministic replay for reproducibility. |

**Out of scope:** the CEO agent, public-world actors (customers, journalists, regulators), the
scenario engine, and the CEO scorecard — owned by other teams. We integrate only through APIs and
the event broker.

## Tech stack

- Python 3.11+
- LLM via an abstract client → **NVIDIA NIM** (OpenAI-compatible endpoint)
- Vector DB for semantic memory

## Getting started

```bash
git clone <repo-url> bitrix-internal-actors
cd bitrix-internal-actors
cp .env.example .env            # fill in NIM endpoint, DB, broker URLs
```

## Layout

```text
packages/   shared libraries (schemas, eventbus, worldstate, llm, memory, authz, agentkit, common)
services/   coo_agent, employee, internal_messaging, coordinator, staff_portal, audit
docs/       architecture, agent-profiles, api, JIRA_BACKLOG.md
```

See `docs/` for the full structure and the Jira backlog.

## Core rules

1. **No privileged access** — agents never see hidden ground truth, other agents' state, future events, or the live CEO score.
2. **Communicate through systems only** — via chat, portal, mail, and the event bus; never direct agent-to-agent calls.
3. **Everything is an event** — every state change is appended to the immutable audit log and is replayable from a seed.
4. **Authority is enforced** — tool calls pass identity → role permission → state check → audit.
5. **Reproducibility first** — seeds, profiles, prompt/model/tool versions recorded per run.
