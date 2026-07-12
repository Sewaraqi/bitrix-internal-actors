"""Crisis-scenario tests mapped to the project's scenario checklist.

Each test names a scenario from the brief. Scenarios that fall inside the
support layers this workstream owns (tools, evidence, guardrails, RAG) are
implemented here. Scenarios owned by layers built by other workstreams
(execution/rollback, intake routing, worldstate replay/snapshot) are marked
``skip`` with the owning layer noted, so the checklist stays visible and the
tests are ready to fill in once those layers land.
"""

from __future__ import annotations

import pytest

from mcp_core import ToolContext
from schemas import (
    ActionType,
    ActorRef,
    ApprovalDecision,
    ApprovalStatus,
    EvidenceItem,
    EvidenceType,
    Provenance,
)
from app.guardrails import try_validate
from schemas import LabReport
from app.tools import SelectionContext
from schemas import CrisisCategory, Severity

from mocks.backends import (
    run,
    timeout_backend,
    unavailable_backend,
)
from app.tools import build_tool_stack


def _ctx(role: str = "coo") -> ToolContext:
    return ToolContext(caller_id=role, caller_role=role)


# 1. Salmonella detected -------------------------------------------------
def test_salmonella_detected(gateway, evidence, retriever):
    lab = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, _ctx()))
    assert lab.ok and lab.value.outcome.value == "POSITIVE"
    evidence.ingest_tool_result(
        lab,
        evidence_type=EvidenceType.LAB_TEST,
        summary="Salmonella POSITIVE on Line A",
        source_system="quality_lab",
    )
    assert retriever.retrieve("salmonella response hold line")[0].document.metadata["topic"] == "salmonella"


# 2. Conflicting QA vs Audit evidence -----------------------------------
def test_conflicting_qa_vs_audit(evidence):
    lab_unsafe = EvidenceItem(
        type=EvidenceType.LAB_TEST,
        summary="Lab POSITIVE",
        content={"production_line": "LINE_A", "outcome": "POSITIVE"},
        confidence=0.9,
        reliability=0.95,
        provenance=Provenance(source_system="quality_lab"),
    )
    audit_safe = EvidenceItem(
        type=EvidenceType.INSPECTION,
        summary="Audit shows line passed after manual override",
        content={"subject": "line:LINE_A", "verdict": "SAFE"},
        confidence=0.4,
        reliability=0.3,
        provenance=Provenance(source_system="audit"),
    )
    evidence.add(lab_unsafe)
    evidence.add(audit_safe)
    report = evidence.detect_conflicts()
    assert report.has_conflicts
    assert "line:LINE_A" in {c.subject for c in report.conflicts}


# 3. Tool timeout --------------------------------------------------------
def test_tool_timeout():
    from mcp_core.resilience import ResilientExecutor, ResiliencePolicy, RetryPolicy
    from app.tools import ToolGateway, build_default_catalog, build_mock_client

    backend = timeout_backend(delay=0.5)
    ex = ResilientExecutor(
        ResiliencePolicy(timeout_seconds=0.05, retry=RetryPolicy(max_retries=0))
    )
    gw = ToolGateway(build_mock_client(backend), build_default_catalog(), executor=ex)
    result = run(gw.call("qa.get_lab_report", {"production_line": "LINE_A"}, _ctx()))
    assert result.failed and result.error.code.value == "TIMEOUT"


# 4. Tool unavailable ----------------------------------------------------
def test_tool_unavailable():
    gateway, _ = build_tool_stack(backend=unavailable_backend(tool="inventory.get_snapshot"))
    result = run(gateway.call("inventory.get_snapshot", {"sku": "HT-TUNA-185G"}, _ctx()))
    assert result.failed and result.error.code.value == "UNAVAILABLE"


# 5. Duplicate events ----------------------------------------------------
def test_duplicate_events_deduplicated(gateway, evidence):
    lab = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, _ctx()))
    kw = dict(evidence_type=EvidenceType.LAB_TEST, summary="dup", source_system="qa")
    evidence.ingest_tool_result(lab, **kw)
    evidence.ingest_tool_result(lab, **kw)
    assert len(evidence) == 1


# 6. Missing batch id ----------------------------------------------------
def test_missing_batch_id(gateway):
    result = run(gateway.call("batch.trace", {}, _ctx()))
    assert result.failed and result.error.code.value == "VALIDATION"


# 7. Low-confidence broadens investigation ------------------------------
def test_low_confidence_broadens_selection(selector):
    broad = selector.select_names(
        SelectionContext(category=CrisisCategory.FOOD_SAFETY, severity=Severity.HIGH, confidence=0.2)
    )
    narrow = selector.select_names(
        SelectionContext(category=CrisisCategory.FOOD_SAFETY, severity=Severity.HIGH, confidence=0.95)
    )
    assert len(broad) > len(narrow)


# 8. Unauthorized recall -------------------------------------------------
def test_unauthorized_recall_blocked(authorizer):
    result = authorizer.authorize_action(ActionType.PRODUCT_RECALL, actor_role="coo")
    assert not result.allowed and result.requires_approval


# 9. Human approval rejected --------------------------------------------
def test_human_approval_rejected_blocks_action(authorizer):
    rejected = ApprovalDecision(
        status=ApprovalStatus.REJECTED, decided_by=ActorRef(actor_id="ceo", role="ceo")
    )
    result = authorizer.authorize_action(
        ActionType.PRODUCT_RECALL, actor_role="coo", approval=rejected
    )
    assert not result.allowed


# 10. MCP returns invalid schema ----------------------------------------
def test_mcp_invalid_schema_is_rejected():
    # A malformed lab payload must fail validation instead of being trusted.
    bad = {"report_id": "r1", "production_line": "LINE_A"}  # missing pathogen/outcome/sampled_at
    outcome = try_validate(LabReport, bad)
    assert not outcome.ok


# 11. RAG returns no documents ------------------------------------------
def test_rag_no_documents():
    from rag import build_retriever

    r = build_retriever()
    assert r.retrieve("anything") == []


# --- Scenarios owned by other workstreams (ready to implement) ---------
@pytest.mark.skip(reason="Execution layer (executor/monitor) — orchestrator workstream")
def test_failed_execution():
    ...


@pytest.mark.skip(reason="Execution layer (rollback) — orchestrator workstream")
def test_rollback():
    ...


@pytest.mark.skip(reason="Worldstate/Audit replay — worldstate workstream")
def test_event_replay():
    ...


@pytest.mark.skip(reason="Worldstate snapshot — worldstate workstream")
def test_snapshot_consistency():
    ...
