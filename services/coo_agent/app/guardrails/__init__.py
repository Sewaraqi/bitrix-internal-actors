"""COO Agent Guardrails — protect the system; block unsafe actions.

Public surface:
- :mod:`validation` — reject malformed input at the boundary.
- :mod:`input_policy` — prompt-injection detection and neutralization.
- :mod:`output_policy` — prevent leaks of secrets / internal state.
- :mod:`authorization` — enforce role permissions and mandatory human approval.
"""

from __future__ import annotations

from .authorization import (
    DEFAULT_ROLE_PERMISSIONS,
    AuthorityLevel,
    AuthorizationResult,
    Authorizer,
)
from .input_policy import InjectionSeverity, InputAssessment, InputPolicy
from .output_policy import LeakSeverity, OutputAssessment, OutputPolicy
from .validation import (
    ValidationOutcome,
    try_validate,
    try_validate_event,
    validate,
    validate_event,
)

__all__ = [
    # validation
    "ValidationOutcome",
    "try_validate",
    "validate",
    "try_validate_event",
    "validate_event",
    # input policy
    "InputPolicy",
    "InputAssessment",
    "InjectionSeverity",
    # output policy
    "OutputPolicy",
    "OutputAssessment",
    "LeakSeverity",
    # authorization
    "Authorizer",
    "AuthorizationResult",
    "AuthorityLevel",
    "DEFAULT_ROLE_PERMISSIONS",
]
