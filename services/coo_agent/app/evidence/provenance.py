"""Provenance construction and the tool-result -> evidence mapping.

This is the single place that turns a raw :class:`mcp_core.ToolResult` into an
attributable :class:`schemas.EvidenceItem`. Keeping this mapping here (not in the
tools) preserves the rule that *tools only fetch data* — attaching meaning,
confidence, and chain-of-custody is an evidence-layer concern.

Every evidence item produced here carries explicit provenance answering:
- **who** collected it (``source_actor`` / calling actor),
- **which system** it came from (``source_system``),
- **when** it was collected (``collected_at``, taken from the tool result meta),
- **which tool** produced it (recorded as a ``ProvenanceStep`` action).

Provenance is only ever *appended to*, never rewritten, so traceability
survives every later transformation (dedup, compression).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, Mapping

from mcp_core import ToolResult
from schemas import (
    ActorRef,
    EvidenceItem,
    EvidenceType,
    Provenance,
    ProvenanceStep,
    utcnow,
)

#: Fallback actor when no human/agent is attributable (e.g. a system tool call).
SYSTEM_ACTOR = ActorRef(actor_id="system", role="system", display_name="System")


def build_provenance(
    *,
    source_system: str,
    source_actor: ActorRef | None = None,
    collected_at: datetime | None = None,
    tool: str | None = None,
    caller: ActorRef | None = None,
) -> Provenance:
    """Create a :class:`Provenance` record, seeding the custody chain.

    If ``tool`` is given, a first :class:`ProvenanceStep` records the tool call
    so the item's origin is explicit in the chain.
    """
    when = collected_at or utcnow()
    chain: list[ProvenanceStep] = []
    if tool:
        chain.append(
            ProvenanceStep(
                actor=caller or source_actor or SYSTEM_ACTOR,
                system=source_system,
                action=f"tool_call:{tool}",
                at=when,
            )
        )
    return Provenance(
        source_system=source_system,
        source_actor=source_actor,
        collected_at=when,
        chain=chain,
    )


def append_step(
    provenance: Provenance,
    *,
    actor: ActorRef,
    system: str,
    action: str,
    at: datetime | None = None,
) -> Provenance:
    """Return a copy of ``provenance`` with one custody step appended."""
    step = ProvenanceStep(actor=actor, system=system, action=action, at=at or utcnow())
    return provenance.model_copy(update={"chain": [*provenance.chain, step]})


def with_step(
    item: EvidenceItem,
    *,
    actor: ActorRef,
    system: str,
    action: str,
    at: datetime | None = None,
) -> EvidenceItem:
    """Return a copy of ``item`` whose provenance has one more custody step."""
    updated = append_step(item.provenance, actor=actor, system=system, action=action, at=at)
    return item.model_copy(update={"provenance": updated})


def _content_of(value: Any) -> dict:
    """Best-effort JSON-safe dict view of a tool payload (no data invented)."""
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    if isinstance(value, Mapping):
        return dict(value)
    return {"value": value}


def evidence_from_tool_result(
    result: ToolResult[Any],
    *,
    evidence_type: EvidenceType,
    summary: str,
    source_system: str,
    caller: ActorRef | None = None,
    source_actor: ActorRef | None = None,
    confidence: float = 0.6,
    reliability: float = 0.7,
    related_crisis_id: str | None = None,
    tags: Iterable[str] | None = None,
) -> EvidenceItem:
    """Map a **successful** tool result to an :class:`EvidenceItem` with provenance.

    Raises:
        ValueError: if ``result`` is a failure — failures are not evidence; the
            caller should handle the error (retry/escalate) instead.
    """
    if not result.ok:
        raise ValueError(
            f"cannot build evidence from a failed tool result for '{result.tool}'"
        )
    completed_at = result.meta.completed_at if result.meta else None
    provenance = build_provenance(
        source_system=source_system,
        source_actor=source_actor,
        collected_at=completed_at,
        tool=result.tool,
        caller=caller,
    )
    return EvidenceItem(
        type=evidence_type,
        summary=summary,
        content=_content_of(result.value),
        confidence=confidence,
        reliability=reliability,
        provenance=provenance,
        related_crisis_id=related_crisis_id,
        tags=list(tags or []),
    )


__all__ = [
    "SYSTEM_ACTOR",
    "build_provenance",
    "append_step",
    "with_step",
    "evidence_from_tool_result",
]
