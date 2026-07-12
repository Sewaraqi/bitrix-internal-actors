"""Authorization — enforce the identity -> role -> permission -> approval chain.

Two gates live here:

1. **Tool authorization** — a tool call is allowed only if the caller's role
   holds the tool's ``required_permission``. Enforced *before* the tool runs.
2. **Action authorization** — operational actions inside the COO's mandate run
   autonomously; high-stakes actions (recall, shutdown, public statement,
   regulator disclosure, ...) are ``CEO_APPROVAL_REQUIRED`` and are **never**
   allowed without an ``APPROVED`` :class:`schemas.ApprovalDecision`.

Human approval for CEO-only actions is mandatory and cannot be overridden by any
flag — that invariant is the whole point of this module, so it is encoded in one
place and covered by tests.
"""

from __future__ import annotations

from pydantic import BaseModel

from mcp_core import ToolContext, ToolSpec
from schemas import (
    Action,
    ActionType,
    ApprovalDecision,
    ApprovalStatus,
    AuthorityLevel,
    default_authority,
)

#: Default permission grants per role. Extend via the ``Authorizer`` constructor.
DEFAULT_ROLE_PERMISSIONS: dict[str, set[str]] = {
    "coo": {
        "qa:read",
        "production:read",
        "inventory:read",
        "batch:read",
        "chat:read",
        "chat:write",
        "portal:write",
        "audit:write",
    },
    "ceo": {
        "qa:read",
        "production:read",
        "inventory:read",
        "batch:read",
        "chat:read",
        "chat:write",
        "portal:write",
        "audit:write",
        "recall:write",
        "regulator:write",
    },
    "employee": {"chat:read", "chat:write"},
    "system": set(),
}


class AuthorizationResult(BaseModel):
    """Decision from an authorization gate."""

    model_config = {"frozen": True}

    allowed: bool
    reason: str
    requires_approval: bool = False


class Authorizer:
    """Applies role-permission and approval rules.

    Args:
        role_permissions: role -> granted permission strings; defaults to
            :data:`DEFAULT_ROLE_PERMISSIONS`.
    """

    def __init__(self, role_permissions: dict[str, set[str]] | None = None) -> None:
        self._perms = role_permissions or {k: set(v) for k, v in DEFAULT_ROLE_PERMISSIONS.items()}

    def permissions_for(self, role: str) -> set[str]:
        return set(self._perms.get(role, set()))

    def authorize_tool(self, spec: ToolSpec, ctx: ToolContext) -> AuthorizationResult:
        """Allow a tool call only if the caller's role holds its permission."""
        required = spec.required_permission
        if required is None:
            return AuthorizationResult(allowed=True, reason="no permission required")
        if required in self.permissions_for(ctx.caller_role):
            return AuthorizationResult(
                allowed=True, reason=f"role '{ctx.caller_role}' holds '{required}'"
            )
        return AuthorizationResult(
            allowed=False,
            reason=f"role '{ctx.caller_role}' lacks required permission '{required}'",
        )

    def authorize_action(
        self,
        action: Action | ActionType,
        *,
        actor_role: str = "coo",
        approval: ApprovalDecision | None = None,
    ) -> AuthorizationResult:
        """Decide whether an action may execute.

        CEO-approval-required actions are allowed **only** with an ``APPROVED``
        decision — there is no bypass. COO-autonomous actions are allowed for the
        ``coo``/``ceo`` roles.
        """
        if isinstance(action, Action):
            action_type = action.type
            authority = action.authority or default_authority(action_type)
        else:
            action_type = action
            authority = default_authority(action_type)

        if authority is AuthorityLevel.CEO_APPROVAL_REQUIRED:
            if approval is not None and approval.status is ApprovalStatus.APPROVED:
                return AuthorizationResult(
                    allowed=True,
                    reason=f"{action_type.value} approved by {approval.decided_by.role}",
                    requires_approval=True,
                )
            return AuthorizationResult(
                allowed=False,
                reason=f"{action_type.value} requires human (CEO) approval",
                requires_approval=True,
            )

        # COO-autonomous action.
        if actor_role in {"coo", "ceo"}:
            return AuthorizationResult(
                allowed=True, reason=f"{action_type.value} within {actor_role} mandate"
            )
        return AuthorizationResult(
            allowed=False,
            reason=f"role '{actor_role}' may not perform {action_type.value}",
        )


__all__ = [
    "DEFAULT_ROLE_PERMISSIONS",
    "AuthorizationResult",
    "Authorizer",
    "AuthorityLevel",
]
