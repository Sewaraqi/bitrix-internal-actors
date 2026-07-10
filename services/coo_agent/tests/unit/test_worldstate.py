"""Tests for world-state schemas, stores, and snapshot capture."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import pytest
from pydantic import ValidationError

from packages.schemas import (
    IncidentState,
    IncidentWorkflowStage,
    SnapshotStatus,
    SourceHealth,
    SourceMetadata,
    WorldSnapshot,
    WorldStateFragment,
    WorldStatePayload,
    utcnow,
)
from packages.worldstate import (
    InMemoryIncidentStateStore,
    InMemoryWorldStateStore,
    SnapshotEngine,
    VersionConflictError,
)

# --- קולקטורים מדומים (Mocks) לצורך בדיקת המנוע ---

class SuccessfulCollector:
    name = "qa"

    async def collect(self) -> WorldStateFragment:
        return WorldStateFragment(
            metadata=SourceMetadata(
                source_name=self.name,
                health=SourceHealth.HEALTHY,
            )
        )

class FailingCollector:
    name = "inventory"

    async def collect(self) -> WorldStateFragment:
        raise RuntimeError("inventory unavailable")

class SlowCollector:
    name = "production"

    async def collect(self) -> WorldStateFragment:
        await asyncio.sleep(1.0)
        return WorldStateFragment(
            metadata=SourceMetadata(source_name=self.name)
        )

# --- בדיקות יחידה (Unit Tests) ---

def test_incident_rejects_invalid_transition() -> None:
    """בדיקה שרק מעברים מותרים ב-State Machine של ה-Incident מאושרים."""
    incident = IncidentState()

    with pytest.raises(ValueError, match="invalid incident transition"):
        incident.transition(IncidentWorkflowStage.EXECUTING)

def test_incident_transition_increments_version() -> None:
    """בדיקה שמעבר שלב תקין מעלה את גרסת האובייקט (Optimistic Lock)."""
    incident = IncidentState()

    updated = incident.transition(IncidentWorkflowStage.SNAPSHOT)

    assert incident.version == 0
    assert updated.version == 1
    assert updated.workflow_stage is IncidentWorkflowStage.SNAPSHOT

def test_snapshot_is_immutable() -> None:
    """וידאו שנתוני ה-Snapshot קפואים לחלוטין (frozen=True) ולא ניתנים לשינוי ישיר."""
    now = utcnow()
    payload = WorldStatePayload()

    snapshot = WorldSnapshot.create(
        incident_id="incident_1",
        state_version=0,
        status=SnapshotStatus.COMPLETE,
        capture_started_at=now,
        capture_completed_at=now,
        captured_data=payload,
    )

    with pytest.raises(ValidationError):
        # ניסיון שינוי ישיר שחייב להיכשל על ידי Pydantic
        snapshot.state_version = 2

def test_snapshot_integrity_is_valid() -> None:
    """בדיקה שמנגנון בדיקת שלמות הנתונים (Integrity Validation) תקין."""
    now = utcnow()

    snapshot = WorldSnapshot.create(
        incident_id="incident_1",
        state_version=0,
        status=SnapshotStatus.COMPLETE,
        capture_started_at=now,
        capture_completed_at=now,
        captured_data=WorldStatePayload(),
    )

    assert snapshot.verify_integrity()

def test_stale_source_metadata_is_detected() -> None:
    """בדיקה שמערכת המטא-דאטה מזהה נתון מיושן שעבר את מגבלת הזמן (Staleness)."""
    observed_at = utcnow() - timedelta(minutes=10)

    metadata = SourceMetadata(
        source_name="qa",
        observed_at=observed_at,
        fetched_at=utcnow(),
    )

    assert metadata.is_stale(max_age_seconds=300)

# --- בדיקות אסינכרוניות מוגנות באמצעות asyncio.run ---

def test_snapshot_engine_returns_partial_on_collector_failure() -> None:
    """ודא שאם קולקטור אחד קורס, המנוע מייצר Snapshot חלקי ומסמן את המקור החסר."""
    async def run_test():
        engine = SnapshotEngine(
            collectors=(SuccessfulCollector(), FailingCollector()),
        )

        snapshot = await engine.capture_snapshot(
            incident_id="incident_1",
            state_version=1,
        )

        assert snapshot.status is SnapshotStatus.PARTIAL
        assert len(snapshot.missing_sources) == 1
        assert snapshot.missing_sources[0].source == "inventory"

    asyncio.run(run_test())

def test_snapshot_engine_times_out_slow_collector() -> None:
    """ודא שקולקטור איטי נחתך בזמן (Timeout) והמערכת ממשיכה בעבודה בלי להיתקע."""
    async def run_test():
        engine = SnapshotEngine(
            collectors=(SuccessfulCollector(), SlowCollector()),
            per_source_timeout_seconds=0.01,
        )

        snapshot = await engine.capture_snapshot(
            incident_id="incident_1",
            state_version=1,
        )

        assert snapshot.status is SnapshotStatus.PARTIAL
        assert snapshot.missing_sources[0].source == "production"

    asyncio.run(run_test())

def test_world_state_store_rejects_stale_writer() -> None:
    """בדיקת מנגנון OCC בריפוזיטורי הגלובלי - חסימת כתיבה של דאטה ישן."""
    async def run_test():
        store = InMemoryWorldStateStore()
        current = await store.read()

        next_state = current.model_copy(
            update={"state_version": current.state_version + 1}
        )

        # כתיבה ראשונה תקינה
        await store.compare_and_set(
            expected_version=current.state_version,
            new_state=next_state,
        )

        # ניסיון כתיבה שנייה עם אותה גרסה ישנה - חייב להיכשל
        with pytest.raises(VersionConflictError):
            await store.compare_and_set(
                expected_version=current.state_version,
                new_state=next_state,
            )

    asyncio.run(run_test())

def test_incident_store_detects_stale_update() -> None:
    """בדיקת מנגנון OCC בריפוזיטורי ה-Incident - מניעת התנגשויות עדכון."""
    async def run_test():
        store = InMemoryIncidentStateStore()
        incident = IncidentState()
        await store.create(incident)

        updated = incident.transition(IncidentWorkflowStage.SNAPSHOT)
        await store.compare_and_set(
            expected_version=incident.version,
            new_state=updated,
        )

        stale_update = incident.transition(IncidentWorkflowStage.SNAPSHOT)

        with pytest.raises(RuntimeError, match="version conflict"):
            await store.compare_and_set(
                expected_version=incident.version,
                new_state=stale_update,
            )

    asyncio.run(run_test())