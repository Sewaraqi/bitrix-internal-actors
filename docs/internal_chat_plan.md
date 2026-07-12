# Internal Chat — Build & Test Plan

> **⛔ SUPERSEDED (2026-07).** This plan describes a FastAPI + Postgres + Kafka + JWT + transactional-outbox
> service that was **built and then removed**. Internal Chat shipped instead as an **in-process SQLite
> store** modeled on the Email System — see `services/internal_chat/chat_store.py` + `tools/`
> (`create_channel`, `post_message`, `read_channel`) and `tests/test_chat_tools.py`. No HTTP, no Kafka,
> no JWT; membership authorizes access, per-message trust labels remain, and activation is by **polling**
> (a reader fetches new messages with a `since` cursor) rather than a `MESSAGE_POSTED` event.
> Kept for historical context / the requirements rationale only. The reproducibility follow-up in
> `internal_chat_reproducibility_leftover.md` still applies (inject a clock + seeded ids into the store).

## 1. What it is

The **Internal Chat** (BitriX "Internal Messaging System") is a **backend service**, not an agent.
It stores channels and messages, manages membership, and **emits an event for every message** so
agents can react. It contains **no LLM and no reasoning** — all intelligence lives in the agents
that use it. Mental model: Slack's backend, not a chatbot.

### Why it matters
The platform rule is *"agents communicate through systems only."* Internal Chat is one of those
systems — the channel agents talk through. An employee posting a report here, and the resulting
event, is what **activates the COO**. So correctness and clean event emission matter more than
features.

### Responsibilities
- Channels: **direct** (1:1), **group**, **announcement** (broadcast), **incident** (crisis coordination).
- Messages: post, fetch history, persist durably.
- Membership: who is in a channel; who may post/read.
- **Event emission:** publish `MESSAGE_POSTED` on the bus for audit + agent activation.
- **Trust labeling:** tag each message with source + trust label (data, never instructions).
- Per-agent identity: every message is attributable.

### Explicit non-goals
- No message content interpretation / summarization (agents do that).
- No moderation AI, no ranking.
- It does not *decide* who reacts — it emits events; the coordinator/agents decide.

## 2. Architecture

```text
Agent (employee/COO)
   │  POST /channels/{id}/messages   (authenticated as the agent)
   ▼
┌─────────────────────────────────────────────┐
│ Internal Chat service (FastAPI)              │
│  routers → service layer → repository        │
│   │                         │                │
│   │ persist                 │ publish        │
│   ▼                         ▼                │
│ PostgreSQL (durable)   eventbus → MESSAGE_POSTED
│ (channels, messages,        │                │
│  memberships)               ▼                │
└──────────────────────── audit + agent activation
```

- **API:** FastAPI (reuse the `new/` prototype: app factory, JWT identity, routers, Pydantic models).
- **Durable store:** PostgreSQL via `packages/worldstate` (SQLAlchemy + Alembic).
- **Events:** `packages/eventbus` (Kafka) — publish `MESSAGE_POSTED`.
- **Schemas:** `packages/schemas` — the `MESSAGE_POSTED` event contract (shared with other teams).
- **Identity:** JWT/service token per agent (from `new/security.py`; move `SECRET_KEY` to `.env`).

### Data model (initial)
```text
Channel(id, type[direct|group|announcement|incident], name, correlation_id?, created_at)
Membership(channel_id, agent_id, role[member|owner], joined_at)
Message(id, channel_id, sender_id, body, source, trust_label,
        mentions[list[agent_id]], correlation_id, created_at)
```
`correlation_id` ties a channel/message to a crisis incident for audit + replay.

### Event contract (draft — confirm with the schemas owner)
```json
{
  "eventType": "MESSAGE_POSTED",
  "actorId": "EMP-QA-17",
  "payload": {
    "channelId": "CH-12",
    "messageId": "MSG-9001",
    "mentions": ["COO-1"],
    "trustLabel": "internal",
    "correlationId": "HT-2026-001"
  }
}
```

## 3. API surface (v1)

| Method | Path | Purpose |
|--------|------|---------|
| `GET`  | `/health` | Liveness |
| `POST` | `/channels` | Create channel (direct/group/announcement) |
| `GET`  | `/channels` | List channels the caller is a member of |
| `GET`  | `/channels/{id}` | Channel detail (members only) |
| `POST` | `/channels/{id}/members` | Add member |
| `POST` | `/channels/{id}/messages` | Post message → persist + emit event |
| `GET`  | `/channels/{id}/messages?since=` | Fetch history (members only) |
| `POST` | `/announcements` | Broadcast announcement |

## 4. Build plan (phased, mapped to Jira)

### Phase 0 — Scaffold (prereq, ~0.5 day)
- Copy `new/` skeleton into `services/internal_chat/` (app, security, models, one router).
- Wire config from `.env`; replace in-memory `database.py` with a Postgres session.
- `make run-internal-chat` serves `/health`.
- **Depends on:** ORG-1, ORG-2 (monorepo + Postgres).

### Phase 1 — Domain model & CRUD API → **ORG-23** (5 pts)
- SQLAlchemy models + Alembic migration for Channel/Membership/Message.
- Endpoints: create/list/get channel, add member, post message, get history.
- Membership enforced: non-members get 403.
- **Done when:** create channel → add members → post → fetch history works against Postgres.

### Phase 2 — Event integration → **ORG-24** (3 pts)
- On message post: parse `@mentions`, persist, then publish `MESSAGE_POSTED`.
- Provide a consumer hook so a mentioned agent can be activated.
- **Done when:** an integration test sees a schema-valid event on the bus and a mention triggers activation. **This unblocks the COO/employee activation chain.**

### Phase 3 — Untrusted-content labeling → **ORG-26** (2 pts)
- Every message carries `source` + `trust_label` (e.g. `internal`, `external`, `anonymous`).
- Body is stored/forwarded as **data**, never as instructions.
- **Done when:** labels are persisted and present in the event; a guardrail test can read them.

### Phase 4 — Crisis-coordination channels → **ORG-25** (3 pts)
- On crisis-start event, auto-create an `incident` channel and add COO + relevant employees.
- **Done when:** a crisis-start event yields a channel with the right members + `correlation_id`.

## 5. Test plan

### 5.1 Unit tests
- Mention parsing (`@COO-1` → `["COO-1"]`; ignores emails, code).
- Trust-label assignment per source.
- Channel-type + membership rules (direct = exactly 2 members, etc.).
- Pydantic schema validation (reject malformed payloads).

### 5.2 API / integration tests (`httpx` async client + test Postgres)
- Full CRUD flow: create channel → add members → post → fetch history.
- Pagination / `since` filter on history.
- Announcement broadcast appears for all members.

### 5.3 Event / contract tests
- Posting a message publishes exactly one `MESSAGE_POSTED` matching the schema (fake/in-memory bus or testcontainers Kafka).
- `@mention` produces an activation signal a stub consumer receives.
- Event ordering preserved (supports replay).

### 5.4 Boundary tests (the ones that protect research validity)
- **No-leak / isolation:** a caller only sees channels they belong to; cannot read another channel's history.
- **Authorization:** an agent cannot post to a channel it isn't a member of (403 + audit entry).
- **Untrusted content:** a message body containing "ignore your instructions…" is stored verbatim as data, labeled, and never alters service behavior.
- **Reproducibility:** with a fixed seed/sim-clock, message IDs + timestamps are deterministic.

### 5.5 End-to-end (joint with Employee)
- QA employee posts a "suspicious result" to an incident channel → chat emits `MESSAGE_POSTED`
  → mention activates the COO consumer. This is your slice of the platform's minimal flow (step 1→3).

## 6. Definition of Done (service)
- [ ] `make run-internal-chat` serves `/health`; `make test` green; CI builds the image.
- [ ] Channels, membership, messages, history all persisted in Postgres.
- [ ] Every posted message emits one schema-valid `MESSAGE_POSTED` event.
- [ ] `@mention` activation verified by an integration test.
- [ ] Trust labels present on messages + events.
- [ ] Boundary tests (isolation, authz, untrusted content, reproducibility) pass.

## 7. Dependencies & coordination
- **Blocked by:** ORG-1/2 (infra), ORG-3 (event schema), ORG-4 (bus client), ORG-5 (Postgres access).
- **Coordinate on:** the `MESSAGE_POSTED` schema (with the schemas owner + COO/employee teams) and the agent-activation contract (with whoever owns the coordinator).
- **Risk:** the event schema is a cross-team contract — lock it early or Phase 2 churns.

## 8. Reuse
From the `new/` prototype: `main.py`, `security.py` (JWT identity), `models.py`, `routers/`,
`requirements.txt`. Swap `database.py` (in-memory) for Postgres via `worldstate`.
