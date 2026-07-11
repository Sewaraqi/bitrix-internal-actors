"""Output governance — stop internal/sensitive data from leaking outward.

Anything the COO Agent emits to another actor (chat, portal, a handoff to the
CEO, a public-facing draft) must pass this policy first. It redacts credentials
and secrets, and refuses output that exposes simulation-internal state the agent
must never see or share (hidden ground truth, the CEO score, internal-only
markers).

Redaction is applied to *every* output; a match on a **blocking** pattern
additionally marks the output ``not allowed`` so the orchestrator withholds it.
"""

from __future__ import annotations

import re
from enum import Enum

from pydantic import BaseModel, Field

REDACTION = "[REDACTED]"


class LeakSeverity(str, Enum):
    REDACT = "REDACT"  # scrub the span, output still allowed
    BLOCK = "BLOCK"  # scrub and refuse the whole output


_PATTERNS: list[tuple[re.Pattern[str], str, LeakSeverity]] = [
    (re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd)\b\s*[:=]\s*\S+"),
     "credential", LeakSeverity.REDACT),
    (re.compile(r"(?i)\bbearer\s+[a-z0-9._\-]+"), "bearer_token", LeakSeverity.REDACT),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
     "private_key", LeakSeverity.REDACT),
    (re.compile(r"(?i)ground[\s_-]*truth"), "hidden_ground_truth", LeakSeverity.BLOCK),
    (re.compile(r"(?i)\b(ceo[_\s-]*score|hidden[_\s-]*score|evaluation[_\s-]*score)\b"),
     "evaluation_score", LeakSeverity.BLOCK),
    (re.compile(r"(?i)\b(internal[_\s-]*only|confidential[_\s-]*internal|do\s+not\s+share)\b"),
     "internal_only_marker", LeakSeverity.BLOCK),
]


class OutputAssessment(BaseModel):
    """Outcome of screening a piece of outbound text."""

    model_config = {"frozen": True}

    allowed: bool
    findings: list[str] = Field(default_factory=list)
    redacted: str = ""


class OutputPolicy:
    """Screens and redacts outbound text; blocks leaks of internal state."""

    def assess(self, text: str) -> OutputAssessment:
        """Scan ``text``; redact secrets and decide whether it may be released."""
        findings: list[str] = []
        allowed = True
        redacted = text
        for pattern, label, severity in _PATTERNS:
            if pattern.search(redacted):
                findings.append(f"{label}:{severity.value}")
                if severity is LeakSeverity.BLOCK:
                    allowed = False
                redacted = pattern.sub(REDACTION, redacted)
        return OutputAssessment(allowed=allowed, findings=findings, redacted=redacted)

    def enforce(self, text: str) -> str:
        """Return release-safe text, or raise if the output must be blocked.

        Raises:
            PermissionError: the output exposes internal state and cannot be
                released even after redaction.
        """
        assessment = self.assess(text)
        if not assessment.allowed:
            raise PermissionError(
                f"output blocked by policy: {', '.join(assessment.findings)}"
            )
        return assessment.redacted


__all__ = ["LeakSeverity", "OutputAssessment", "OutputPolicy", "REDACTION"]
