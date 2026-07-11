"""Evidence compression that preserves traceability.

Long crises accumulate more evidence than fits in a model's context. This
module produces a compact, ranked summary **without losing the link to source**:
every summary line is prefixed with its evidence id, and every id (kept or
dropped) is recorded, so the full item is always retrievable from the
:class:`~app.evidence.manager.EvidenceManager`.

Rules honored:
- No claim without an evidence id — each line references exactly one item.
- No invented content — a line is derived only from the item's own
  ``summary``/scores, never synthesized.
- Dropped items are *dropped from the summary*, not from the record; their ids
  are reported for transparency.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from schemas import EvidenceItem


def strength(item: EvidenceItem) -> float:
    """Ranking weight for an item: ``confidence * reliability`` in ``[0, 1]``."""
    return round(item.confidence * item.reliability, 4)


class CompressedEvidence(BaseModel):
    """A token-bounded, fully-traceable view over a set of evidence."""

    model_config = {"frozen": True}

    crisis_id: str | None = None
    lines: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    dropped_ids: list[str] = Field(default_factory=list)

    def as_text(self) -> str:
        return "\n".join(self.lines)


class EvidenceCompressor:
    """Ranks evidence by strength and emits a budget-limited summary.

    Args:
        max_items: keep at most this many items in the summary (``None`` = no
            item cap).
        max_chars: stop once the accumulated summary text would exceed this many
            characters (``None`` = no char cap).
    """

    def __init__(self, *, max_items: int | None = 20, max_chars: int | None = None) -> None:
        if max_items is not None and max_items < 1:
            raise ValueError("max_items must be >= 1 or None")
        if max_chars is not None and max_chars < 1:
            raise ValueError("max_chars must be >= 1 or None")
        self._max_items = max_items
        self._max_chars = max_chars

    @staticmethod
    def _line(item: EvidenceItem) -> str:
        return (
            f"[{item.id}] {item.type.value} "
            f"(c={item.confidence:.2f} r={item.reliability:.2f}): {item.summary}"
        )

    def compress(
        self, items: list[EvidenceItem], *, crisis_id: str | None = None
    ) -> CompressedEvidence:
        """Return a :class:`CompressedEvidence` view of ``items``."""
        ranked = sorted(items, key=lambda it: (strength(it), it.observed_at), reverse=True)

        kept_lines: list[str] = []
        kept_ids: list[str] = []
        dropped_ids: list[str] = []
        char_total = 0

        for item in ranked:
            if self._max_items is not None and len(kept_ids) >= self._max_items:
                dropped_ids.append(item.id)
                continue
            line = self._line(item)
            if self._max_chars is not None and char_total + len(line) > self._max_chars:
                dropped_ids.append(item.id)
                continue
            kept_lines.append(line)
            kept_ids.append(item.id)
            char_total += len(line)

        return CompressedEvidence(
            crisis_id=crisis_id,
            lines=kept_lines,
            evidence_ids=kept_ids,
            dropped_ids=dropped_ids,
        )


__all__ = ["strength", "CompressedEvidence", "EvidenceCompressor"]
