"""COO Agent Evidence layer — reliable, attributable, conflict-aware evidence.

Public surface:
- :mod:`provenance` — build provenance and map tool results to evidence.
- :mod:`manager` — store, dedup, rank, bundle, and mark-conflicts.
- :mod:`compressor` — token-bounded, traceable summaries.
- :mod:`conflict_resolver` — detect contradictions and forward them to Risk.
"""

from __future__ import annotations

from .compressor import CompressedEvidence, EvidenceCompressor, strength
from .conflict_resolver import (
    Conflict,
    ConflictReport,
    ConflictResolver,
    Verdict,
    default_verdict,
)
from .manager import CONFLICT_TAG, EvidenceManager
from .provenance import (
    SYSTEM_ACTOR,
    append_step,
    build_provenance,
    evidence_from_tool_result,
    with_step,
)

__all__ = [
    # provenance
    "SYSTEM_ACTOR",
    "build_provenance",
    "append_step",
    "with_step",
    "evidence_from_tool_result",
    # manager
    "EvidenceManager",
    "CONFLICT_TAG",
    # compressor
    "strength",
    "CompressedEvidence",
    "EvidenceCompressor",
    # conflicts
    "Verdict",
    "default_verdict",
    "Conflict",
    "ConflictReport",
    "ConflictResolver",
]
