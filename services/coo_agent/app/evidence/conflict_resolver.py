"""Conflict detection across evidence — mark, don't resolve.

When evidence disagrees (QA says the batch passed; audit shows a manual
override; an employee reports an abnormal smell) the evidence layer must **not**
pick a winner. Guessing hides risk. Instead it:

1. detects the contradiction,
2. marks the involved evidence, and
3. forwards a structured :class:`ConflictReport` to the Risk layer, which decides
   how to weigh it (typically fail-safe escalation).

Detection is driven by a pluggable ``verdict_fn`` that maps an evidence item to
a ``(subject, verdict)`` pair. The default understands the mock payloads
(lab reports) and a generic ``content['subject']`` / ``content['verdict']``
convention, so the orchestrator can annotate other evidence without changing
this module. Items the function can't classify are simply ignored for conflict
purposes (never dropped).
"""

from __future__ import annotations

from collections import defaultdict
from enum import Enum
from typing import Callable

from pydantic import BaseModel, Field

from schemas import EvidenceItem, EvidenceType


class Verdict(str, Enum):
    """Normalized stance a piece of evidence takes about a subject."""

    SAFE = "SAFE"
    UNSAFE = "UNSAFE"
    UNKNOWN = "UNKNOWN"


VerdictFn = Callable[[EvidenceItem], "tuple[str, Verdict] | None"]


def default_verdict(item: EvidenceItem) -> "tuple[str, Verdict] | None":
    """Extract a ``(subject, verdict)`` for common evidence shapes.

    - ``LAB_TEST``: subject is the production line; POSITIVE pathogen -> UNSAFE,
      NEGATIVE -> SAFE, otherwise UNKNOWN.
    - anything else: uses ``content['subject']`` + ``content['verdict']`` if
      present (verdict parsed case-insensitively against :class:`Verdict`).

    Returns ``None`` when the item cannot be classified.
    """
    content = item.content or {}
    if item.type is EvidenceType.LAB_TEST:
        line = content.get("production_line")
        if not line:
            return None
        outcome = str(content.get("outcome", "")).upper()
        if outcome == "POSITIVE":
            verdict = Verdict.UNSAFE
        elif outcome == "NEGATIVE":
            verdict = Verdict.SAFE
        else:
            verdict = Verdict.UNKNOWN
        return f"line:{line}", verdict

    subject = content.get("subject")
    raw_verdict = content.get("verdict")
    if subject and raw_verdict is not None:
        try:
            return str(subject), Verdict(str(raw_verdict).upper())
        except ValueError:
            return None
    return None


class Conflict(BaseModel):
    """A detected contradiction about one subject."""

    model_config = {"frozen": True}

    subject: str
    kind: str = "VERDICT_CONTRADICTION"
    evidence_ids: list[str] = Field(default_factory=list)
    description: str = ""


class ConflictReport(BaseModel):
    """All conflicts found in a set of evidence, for hand-off to Risk."""

    model_config = {"frozen": True}

    conflicts: list[Conflict] = Field(default_factory=list)

    @property
    def has_conflicts(self) -> bool:
        return bool(self.conflicts)

    @property
    def conflicted_evidence_ids(self) -> set[str]:
        ids: set[str] = set()
        for conflict in self.conflicts:
            ids.update(conflict.evidence_ids)
        return ids


class ConflictResolver:
    """Detects conflicts; it never selects a side or mutates confidence."""

    def __init__(self, verdict_fn: VerdictFn = default_verdict) -> None:
        self._verdict_fn = verdict_fn

    def detect(self, items: list[EvidenceItem]) -> ConflictReport:
        """Group evidence by subject and flag subjects with opposing verdicts."""
        by_subject: dict[str, dict[Verdict, list[str]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for item in items:
            classified = self._verdict_fn(item)
            if classified is None:
                continue
            subject, verdict = classified
            by_subject[subject][verdict].append(item.id)

        conflicts: list[Conflict] = []
        for subject, verdicts in sorted(by_subject.items()):
            if verdicts.get(Verdict.SAFE) and verdicts.get(Verdict.UNSAFE):
                ids = sorted(
                    [*verdicts[Verdict.SAFE], *verdicts[Verdict.UNSAFE]]
                )
                conflicts.append(
                    Conflict(
                        subject=subject,
                        evidence_ids=ids,
                        description=(
                            f"Contradictory safe/unsafe evidence for {subject}: "
                            f"{len(verdicts[Verdict.SAFE])} SAFE vs "
                            f"{len(verdicts[Verdict.UNSAFE])} UNSAFE."
                        ),
                    )
                )
        return ConflictReport(conflicts=conflicts)


__all__ = [
    "Verdict",
    "VerdictFn",
    "default_verdict",
    "Conflict",
    "ConflictReport",
    "ConflictResolver",
]
