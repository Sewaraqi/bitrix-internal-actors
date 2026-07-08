"""Unit tests for the Evidence layer: provenance, dedup, conflicts, compression."""

from __future__ import annotations

from mcp_core import MCPError, ToolContext, ToolResult
from schemas import (
    ActorRef,
    EvidenceItem,
    EvidenceType,
    Provenance,
)
from app.evidence import (
    ConflictResolver,
    EvidenceManager,
    EvidenceCompressor,
    evidence_from_tool_result,
    strength,
)

from mocks.backends import run


def _ctx() -> ToolContext:
    return ToolContext(caller_id="coo", caller_role="coo")


def _safe_item(summary: str, subject: str, verdict: str, conf=0.5, rel=0.5) -> EvidenceItem:
    return EvidenceItem(
        type=EvidenceType.INSPECTION,
        summary=summary,
        content={"subject": subject, "verdict": verdict},
        confidence=conf,
        reliability=rel,
        provenance=Provenance(source_system="qa_manual"),
        related_crisis_id="crisis_test",
    )


def test_provenance_records_tool_and_system(gateway):
    lab = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, _ctx()))
    item = evidence_from_tool_result(
        lab,
        evidence_type=EvidenceType.LAB_TEST,
        summary="lab",
        source_system="quality_lab",
    )
    assert item.provenance.source_system == "quality_lab"
    assert item.provenance.chain[0].action == "tool_call:qa.get_lab_report"


def test_cannot_build_evidence_from_failed_result():
    failed = ToolResult.from_exception("qa", MCPError("boom"))
    try:
        evidence_from_tool_result(
            failed, evidence_type=EvidenceType.LAB_TEST, summary="x", source_system="s"
        )
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_duplicate_events_are_deduplicated_and_provenance_merged(gateway, evidence):
    lab = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, _ctx()))
    kwargs = dict(
        evidence_type=EvidenceType.LAB_TEST,
        summary="Salmonella POSITIVE on Line A",
        source_system="quality_lab",
        confidence=0.9,
        reliability=0.95,
    )
    first = evidence.ingest_tool_result(lab, **kwargs)
    second = evidence.ingest_tool_result(lab, **kwargs)
    assert first.id == second.id
    assert len(evidence) == 1
    assert len(second.provenance.chain) == 2  # both custody steps kept


def test_conflicting_evidence_is_detected_not_resolved(evidence):
    # QA report (LAB positive) says unsafe; a manual "pass" says safe.
    unsafe = EvidenceItem(
        type=EvidenceType.LAB_TEST,
        summary="Salmonella POSITIVE on Line A",
        content={"production_line": "LINE_A", "outcome": "POSITIVE"},
        confidence=0.9,
        reliability=0.95,
        provenance=Provenance(source_system="quality_lab"),
    )
    safe = _safe_item("QA manual pass", "line:LINE_A", "SAFE")
    evidence.add(unsafe)
    evidence.add(safe)
    report = evidence.mark_conflicts()
    assert report.has_conflicts
    assert "line:LINE_A" in {c.subject for c in report.conflicts}
    # Non-destructive: confidences unchanged, items tagged.
    conflicted = [i for i in evidence.items() if "conflict" in i.tags]
    assert len(conflicted) == 2


def test_ranking_orders_by_strength(evidence):
    weak = _safe_item("weak", "s1", "SAFE", conf=0.2, rel=0.2)
    strong = _safe_item("strong", "s2", "SAFE", conf=0.9, rel=0.9)
    evidence.add(weak)
    evidence.add(strong)
    ranked = evidence.ranked()
    assert ranked[0].id == strong.id
    assert strength(strong) > strength(weak)


def test_compression_keeps_ids_and_respects_item_cap():
    items = [_safe_item(f"item {i}", f"s{i}", "SAFE", conf=0.5 + i / 100) for i in range(5)]
    comp = EvidenceCompressor(max_items=3).compress(items)
    assert len(comp.evidence_ids) == 3
    assert len(comp.dropped_ids) == 2
    for line in comp.lines:
        assert any(eid in line for eid in comp.evidence_ids)
