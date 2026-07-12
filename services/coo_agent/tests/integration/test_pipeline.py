"""Integration test: the investigation pipeline across support layers.

Exercises Tools -> Evidence -> RAG together (the read-only investigation phase
the orchestrator would drive), asserting that structured, traceable evidence and
relevant SOPs come out the other end.
"""

from __future__ import annotations

from mcp_core import ToolContext
from schemas import CrisisCategory, EvidenceType, Severity
from app.tools import SelectionContext

from mocks.backends import run

_ARGS = {
    "qa.get_lab_report": {"production_line": "LINE_A"},
    "batch.trace": {"batch_id": "B-2026-0715-A"},
    "inventory.get_snapshot": {"sku": "HT-TUNA-185G"},
    "production.get_status": {},
}
_TYPES = {
    "qa.get_lab_report": EvidenceType.LAB_TEST,
    "batch.trace": EvidenceType.DOCUMENT,
    "inventory.get_snapshot": EvidenceType.DOCUMENT,
    "production.get_status": EvidenceType.SENSOR_READING,
}


def test_investigation_gathers_traceable_evidence_and_sops(
    gateway, selector, evidence, retriever
):
    ctx = ToolContext(caller_id="coo", caller_role="coo")
    selection = SelectionContext(
        category=CrisisCategory.FOOD_SAFETY, severity=Severity.HIGH, confidence=0.3
    )

    for name in selector.select_names(selection):
        result = run(gateway.call(name, _ARGS.get(name, {}), ctx))
        if result.ok:
            evidence.ingest_tool_result(
                result,
                evidence_type=_TYPES.get(name, EvidenceType.OTHER),
                summary=f"{name} result",
                source_system=name.split(".")[0],
                confidence=0.8,
                reliability=0.85,
            )

    # Multiple independent pieces of evidence gathered, each with provenance.
    assert len(evidence) >= 3
    for item in evidence.items():
        assert item.provenance.chain, "evidence must carry a custody chain"

    # The bundle is traceable (every claim has an id).
    bundle = evidence.bundle()
    assert bundle.evidence_ids
    assert bundle.crisis_id == "crisis_test"

    # RAG surfaces the relevant SOP for this crisis.
    sops = retriever.retrieve("salmonella positive production line hold batch recall")
    assert sops
    assert sops[0].document.metadata.get("topic") in {"salmonella", "recall", "food_safety"}


def test_partial_evidence_when_one_tool_is_down(backend, gateway, evidence):
    ctx = ToolContext(caller_id="coo", caller_role="coo")
    backend.fail_tools.add("inventory.get_snapshot")  # one system down

    lab = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, ctx))
    inv = run(gateway.call("inventory.get_snapshot", {"sku": "HT-TUNA-185G"}, ctx))

    assert lab.ok  # healthy tool still works
    assert inv.failed and inv.error.code.value == "UNAVAILABLE"

    # Investigation continues with partial evidence.
    evidence.ingest_tool_result(
        lab, evidence_type=EvidenceType.LAB_TEST, summary="lab", source_system="qa"
    )
    assert len(evidence) == 1
