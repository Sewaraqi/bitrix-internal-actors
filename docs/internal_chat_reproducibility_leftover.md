# Internal Chat — Reproducibility (LEFTOVER / deferred)

> **Status:** NOT designed yet. Blocked on another team. Do **not** implement until the
> dependencies below ship. This file records exactly what to change so it can be picked up
> cleanly later.

> **Note (2026-07):** Internal Chat is now the in-process `services/internal_chat/chat_store.py`
> (the old `service.py`/`models.py` referenced below were removed). The point still stands: the store
> stamps rows with `datetime.now(timezone.utc)` (microsecond) and `uuid4()`, so runs aren't yet
> replay-deterministic. When the shared clock + seeded-id convention land, inject them into
> `chat_store` (replace `_now()` and the `uuid4()` calls) instead of the classes named below.

---

## Why this is deferred

The research lists a **provided** global tool:

> **Time service (NTP)** — "One shared clock. Sets the date and time for the whole world."

and the original `internal_chat_plan.md` (boundary test 5.4) requires:

> **Reproducibility:** with a fixed seed / sim-clock, message IDs + timestamps are deterministic.

Both depend on shared, world-level services that another team owns:

| Dependency | Owner | Status |
|---|---|---|
| Time service (shared sim-clock) | platform / world-tools team | not built |
| Seedable ID generation convention (so IDs are deterministic across a run) | platform / world-tools team | not built |

Until those exist, the Internal Chat service uses `datetime.now(timezone.utc)` and random
`uuid4()` — fine for functional correctness, **not** reproducible for replay/scoring. That is an
accepted, temporary limitation.

---

## What changes once the Time service + ID convention land

### 1. Inject a clock instead of calling `datetime.now`

`packages/worldstate/` (or a new `packages/simclock/`) should expose a `Clock` protocol:

```python
from typing import Protocol
from datetime import datetime

class Clock(Protocol):
    def now(self) -> datetime: ...

class WallClock:
    def now(self) -> datetime:
        from datetime import timezone
        return datetime.now(timezone.utc)

class SimClock:
    """Backed by the shared Time service; advances deterministically per run."""
    def __init__(self, source) -> None: ...
    def now(self) -> datetime: ...
```

Then in `service.py`, the `InternalChatService` takes a `clock` and stamps rows itself
instead of relying on the model `default=`:

```python
def __init__(self, session, publisher, clock: Clock) -> None:
    self._clock = clock
    ...

msg = Message(..., created_at=self._clock.now())
```

Remove `default=_now` from `Channel`, `Membership`, `Message`, `OutboxEvent` in `models.py`
so timestamps only ever come from the injected clock (no hidden wall-clock fallback).

### 2. Seedable IDs

Replace `default=lambda: str(uuid.uuid4())` with an injected `IdFactory` seeded per run, so a
replay with the same seed yields the same `channel_id` / `message_id` sequence:

```python
class IdFactory(Protocol):
    def new(self, prefix: str) -> str: ...   # e.g. "MSG-9001"
```

### 3. Restore the reproducibility boundary test

Add to `services/internal_chat/tests/test_boundary.py`:

```python
def test_reproducible_ids_and_timestamps(seeded_client):
    """Two runs with the same seed + sim-clock produce identical message IDs and timestamps."""
    run_a = _post_fixed_script(seeded_client(seed=42))
    run_b = _post_fixed_script(seeded_client(seed=42))
    assert [m["id"] for m in run_a] == [m["id"] for m in run_b]
    assert [m["created_at"] for m in run_a] == [m["created_at"] for m in run_b]
```

### 4. Wire the clock/IdFactory through DI

Add `get_clock` / `get_id_factory` to `dependencies.py` and pass them into `get_service`, with
test overrides supplying deterministic fakes (mirrors how `get_publisher` is overridden today).

---

## Definition of Done (for this leftover, later)

- [ ] Time service client + `SimClock` available from a shared package
- [ ] All timestamps in chat come from the injected clock; `default=_now` removed from models
- [ ] All IDs come from a seeded `IdFactory`
- [ ] `test_reproducible_ids_and_timestamps` passes: same seed → identical IDs + timestamps
- [ ] Migration unchanged (columns are the same; only how they're populated changes)

---

## Cross-reference
- Main plan: [`internal_chat_implementation_plan.md`](./internal_chat_implementation_plan.md)
- Original build plan: [`internal_chat_plan.md`](./internal_chat_plan.md) (§5.4 boundary tests)
- Research: `AI_CEO_Crisis_Research.md` ("Global tools every agent can use" → Time service)
