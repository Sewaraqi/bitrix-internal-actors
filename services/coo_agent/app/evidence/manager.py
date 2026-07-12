"""Evidence Manager — the reliable substrate every decision rests on.

Central store and coordinator for the evidence layer. It:
- ingests tool results as attributable :class:`schemas.EvidenceItem` (via
  :mod:`provenance`),
- **deduplicates** identical observations while *merging* their provenance (so
  duplicate events strengthen the record instead of bloating it, and no custody
  is lost),
- ranks evidence by strength (``confidence * reliability``),
- compiles :class:`schemas.EvidenceBundle` snapshots for a decision,
- detects conflicts (delegating to :class:`ConflictResolver`) and can *mark* the
  involved items without ever resolving the conflict itself.

It never summarizes without ids and never discards a source; compression and
conflict handling are non-destructive.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable

from mcp_core import ToolResult
from schemas import (
    ActorRef,
    EvidenceBundle,
    EvidenceItem,
    EvidenceType,
)

from .compressor import CompressedEvidence, EvidenceCompressor, strength
from .conflict_resolver import ConflictReport, ConflictResolver
from .provenance import evidence_from_tool_result

CONFLICT_TAG = "conflict"


def _fingerprint(item: EvidenceItem) -> str:
    """Identity of an *observation* (ignores id/timestamps/provenance).

    Two items with the same type, summary, source system, and content are the
    same observation reported more than once.
    """
    payload = {
        "type": item.type.value,
        "summary": item.summary,
        "source_system": item.provenance.source_system,
        "content": item.content,
    }
    blob = json.dumps(payload, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


class EvidenceManager:
    """Stores, deduplicates, ranks, and bundles evidence for one investigation."""

    def __init__(
        self,
        *,
        crisis_id: str | None = None,
        compressor: EvidenceCompressor | None = None,
        conflict_resolver: ConflictResolver | None = None,
    ) -> None:
        self._crisis_id = crisis_id
        self._items: dict[str, EvidenceItem] = {}
        self._by_fingerprint: dict[str, str] = {}
        self._compressor = compressor or EvidenceCompressor()
        self._conflicts = conflict_resolver or ConflictResolver()

    # -- ingestion --------------------------------------------------------

    def add(self, item: EvidenceItem) -> EvidenceItem:
        """Add an item, or merge provenance into an existing duplicate.

        Returns the stored item (the existing one when a duplicate is detected).
        """
        fingerprint = _fingerprint(item)
        existing_id = self._by_fingerprint.get(fingerprint)
        if existing_id is not None:
            merged = self._merge(self._items[existing_id], item)
            self._items[existing_id] = merged
            return merged
        self._items[item.id] = item
        self._by_fingerprint[fingerprint] = item.id
        return item

    def ingest_tool_result(
        self,
        result: ToolResult[Any],
        *,
        evidence_type: EvidenceType,
        summary: str,
        source_system: str,
        caller: ActorRef | None = None,
        source_actor: ActorRef | None = None,
        confidence: float = 0.6,
        reliability: float = 0.7,
        tags: Iterable[str] | None = None,
    ) -> EvidenceItem:
        """Map a successful tool result to evidence and store it."""
        item = evidence_from_tool_result(
            result,
            evidence_type=evidence_type,
            summary=summary,
            source_system=source_system,
            caller=caller,
            source_actor=source_actor,
            confidence=confidence,
            reliability=reliability,
            related_crisis_id=self._crisis_id,
            tags=tags,
        )
        return self.add(item)

    @staticmethod
    def _merge(existing: EvidenceItem, duplicate: EvidenceItem) -> EvidenceItem:
        """Fold a duplicate's provenance chain and tags into the kept item."""
        merged_chain = [*existing.provenance.chain, *duplicate.provenance.chain]
        merged_prov = existing.provenance.model_copy(update={"chain": merged_chain})
        merged_tags = list(dict.fromkeys([*existing.tags, *duplicate.tags]))
        return existing.model_copy(
            update={"provenance": merged_prov, "tags": merged_tags}
        )

    # -- access -----------------------------------------------------------

    def get(self, evidence_id: str) -> EvidenceItem:
        return self._items[evidence_id]

    def items(self) -> list[EvidenceItem]:
        return list(self._items.values())

    def ranked(self) -> list[EvidenceItem]:
        """Evidence sorted strongest-first (strength, then most recent)."""
        return sorted(
            self._items.values(),
            key=lambda it: (strength(it), it.observed_at),
            reverse=True,
        )

    def bundle(self, *, compiled_by: ActorRef | None = None) -> EvidenceBundle:
        """Compile the current evidence into a bundle for a decision."""
        return EvidenceBundle(
            crisis_id=self._crisis_id,
            items=self.ranked(),
            compiled_by=compiled_by,
        )

    def compress(self) -> CompressedEvidence:
        """Token-bounded, fully-traceable summary of the current evidence."""
        return self._compressor.compress(self.items(), crisis_id=self._crisis_id)

    # -- conflicts (detect + mark, never resolve) -------------------------

    def detect_conflicts(self) -> ConflictReport:
        """Return contradictions among the stored evidence (no mutation)."""
        return self._conflicts.detect(self.items())

    def mark_conflicts(self, report: ConflictReport | None = None) -> ConflictReport:
        """Tag conflicted items with ``conflict`` (non-destructive) and return the report.

        Marking aids explainability/observability; it does **not** change any
        confidence or pick a side — that is the Risk layer's job.
        """
        report = report or self.detect_conflicts()
        for evidence_id in report.conflicted_evidence_ids:
            item = self._items.get(evidence_id)
            if item is None or CONFLICT_TAG in item.tags:
                continue
            self._items[evidence_id] = item.model_copy(
                update={"tags": [*item.tags, CONFLICT_TAG]}
            )
        return report

    def __len__(self) -> int:
        return len(self._items)


__all__ = ["EvidenceManager", "CONFLICT_TAG"]
