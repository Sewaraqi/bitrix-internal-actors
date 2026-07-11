"""Cost tracking — a per-component cost tree for a crisis run.

Records token usage and dollar cost for each LLM/tool step so a run's total cost
can be attributed and audited (the "cost tree" the architecture references).
Pricing is configurable; unknown models simply contribute zero estimated cost
unless an explicit ``cost_usd`` is supplied.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

#: Illustrative pricing per 1K tokens (USD). Override via ``CostTracker(pricing=...)``.
DEFAULT_PRICING: dict[str, tuple[float, float]] = {
    # model_name: (input_per_1k, output_per_1k)
    "default-small": (0.0002, 0.0006),
    "default-large": (0.003, 0.015),
}


def estimate_cost(
    model: str,
    tokens_in: int,
    tokens_out: int,
    pricing: dict[str, tuple[float, float]] | None = None,
) -> float:
    """Estimate USD cost for a call; ``0.0`` if the model is unpriced."""
    table = pricing or DEFAULT_PRICING
    rates = table.get(model)
    if rates is None:
        return 0.0
    in_rate, out_rate = rates
    return round((tokens_in / 1000.0) * in_rate + (tokens_out / 1000.0) * out_rate, 6)


class CostEntry(BaseModel):
    """A single billable step."""

    model_config = {"frozen": True}

    component: str
    model: str = ""
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0.0)


class CostTracker:
    """Accumulates :class:`CostEntry` records and reports totals/breakdowns."""

    def __init__(self, pricing: dict[str, tuple[float, float]] | None = None) -> None:
        self._pricing = pricing or DEFAULT_PRICING
        self._entries: list[CostEntry] = []

    def record(
        self,
        component: str,
        *,
        model: str = "",
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float | None = None,
    ) -> CostEntry:
        """Record a step; estimates cost from pricing if ``cost_usd`` is omitted."""
        if cost_usd is None:
            cost_usd = estimate_cost(model, tokens_in, tokens_out, self._pricing)
        entry = CostEntry(
            component=component,
            model=model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=cost_usd,
        )
        self._entries.append(entry)
        return entry

    def entries(self) -> list[CostEntry]:
        return list(self._entries)

    def total_cost(self) -> float:
        return round(sum(entry.cost_usd for entry in self._entries), 6)

    def total_tokens(self) -> int:
        return sum(entry.tokens_in + entry.tokens_out for entry in self._entries)

    def by_component(self) -> dict[str, float]:
        """Cost attributed to each component (the cost tree, flattened)."""
        tree: dict[str, float] = {}
        for entry in self._entries:
            tree[entry.component] = round(tree.get(entry.component, 0.0) + entry.cost_usd, 6)
        return tree


__all__ = ["DEFAULT_PRICING", "estimate_cost", "CostEntry", "CostTracker"]
