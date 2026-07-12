"""Dynamic Tool Selection.

The COO Agent must **not** mount every tool for every event — that is slow,
expensive, and widens the attack/error surface. This module picks the relevant
subset from the :class:`~app.tools.registry.ToolCatalog` based on:

- **crisis category** — a food-safety event needs the lab and batch tools; a
  supply event does not.
- **severity** — impactful tools are gated behind a minimum severity.
- **playbook** — tools the chosen playbook explicitly requires are always kept.
- **confidence** — when the router is very confident, selection *narrows* to the
  category-specific tools; when unsure, it stays *broad* to investigate widely.
- **phase** — during investigation only READ tools are mounted; WRITE (action)
  tools are admitted later, once an action is authorized.

The selector is pure policy over metadata: it reads catalog entries and returns
a subset. It performs no I/O and makes no tool calls, so it is trivially
unit-testable.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from mcp_core import SideEffect
from schemas import CrisisCategory, Severity

from .registry import ToolCatalog, ToolMetadata


class SelectionContext(BaseModel):
    """Inputs that drive tool selection for one investigation/step."""

    model_config = ConfigDict(frozen=True)

    category: CrisisCategory = CrisisCategory.OTHER
    severity: Severity = Severity.MODERATE
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    playbook_tools: frozenset[str] = Field(default_factory=frozenset)
    include_write: bool = False


class ToolSelector:
    """Selects a relevant tool subset from a catalog for a given context.

    Args:
        catalog: the tool metadata index.
        narrow_confidence: at/above this confidence, prune generic tools and keep
            only category-specific (+ playbook) tools.
    """

    def __init__(self, catalog: ToolCatalog, *, narrow_confidence: float = 0.8) -> None:
        self._catalog = catalog
        self._narrow_confidence = narrow_confidence

    def select(self, ctx: SelectionContext) -> list[ToolMetadata]:
        """Return the tool metadata to mount for ``ctx`` (deterministic order)."""
        narrow = ctx.confidence >= self._narrow_confidence
        selected: dict[str, ToolMetadata] = {}

        for meta in self._catalog.all():
            # Playbook-required tools are always kept (respecting the phase gate).
            if meta.name in ctx.playbook_tools:
                if ctx.include_write or meta.side_effect is SideEffect.READ:
                    selected[meta.name] = meta
                continue

            if not meta.is_relevant(ctx.category, ctx.severity):
                continue
            if not ctx.include_write and meta.side_effect is SideEffect.WRITE:
                continue
            # When highly confident, drop generic tools (no category affinity).
            if narrow and not meta.crisis_categories:
                continue
            selected[meta.name] = meta

        return sorted(selected.values(), key=lambda m: (m.category.value, m.name))

    def select_names(self, ctx: SelectionContext) -> list[str]:
        """Convenience: just the selected tool names, in deterministic order."""
        return [meta.name for meta in self.select(ctx)]


__all__ = ["SelectionContext", "ToolSelector"]
