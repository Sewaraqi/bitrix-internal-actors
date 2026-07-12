"""Tool catalog and the resilient gateway the rest of the COO Agent calls through.

Two responsibilities live here, both about *governing* tool access (not about
how any individual tool works):

- :class:`ToolCatalog` — a metadata index (category, authority, relevance) the
  :mod:`selector` uses for **Dynamic Tool Selection**. The agent asks for the
  right tool; it never needs to know a tool's internals.
- :class:`ToolGateway` — the single call surface every caller uses. It wraps
  each invocation in the MCP resilience harness (timeout / retry / breaker) and,
  for idempotent READ tools, serves from an optional result cache. It never
  raises: failures come back as a structured :class:`mcp_core.ToolResult`.

Business decisions are **not** made here — the gateway only fetches data safely
and hands the structured result upward.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, Mapping, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field

from mcp_core import MCPClient, SideEffect, ToolResult, ToolSpec
from mcp_core.resilience import ResilientExecutor
from schemas import CrisisCategory, Severity


class ToolCategory(str, Enum):
    """Functional grouping of tools, used for selection and observability."""

    QUALITY_LAB = "QUALITY_LAB"
    PRODUCTION = "PRODUCTION"
    INVENTORY = "INVENTORY"
    BATCH_TRACE = "BATCH_TRACE"
    AUDIT = "AUDIT"
    INTERNAL_CHAT = "INTERNAL_CHAT"
    STAFF_PORTAL = "STAFF_PORTAL"
    RAG = "RAG"
    OTHER = "OTHER"


class ToolMetadata(BaseModel):
    """Selection metadata describing when a tool is relevant.

    Extends the transport-level :class:`mcp_core.ToolSpec` with COO-specific
    hints. ``crisis_categories`` empty means "relevant to any crisis";
    ``min_severity`` gates expensive/impactful tools to serious incidents.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    category: ToolCategory
    side_effect: SideEffect = SideEffect.READ
    required_permission: str | None = None
    crisis_categories: frozenset[CrisisCategory] = Field(default_factory=frozenset)
    min_severity: Severity = Severity.LOW
    tags: frozenset[str] = Field(default_factory=frozenset)
    description: str = ""

    def is_relevant(self, category: CrisisCategory, severity: Severity) -> bool:
        """Whether this tool should be mounted for the given crisis context."""
        if severity.rank < self.min_severity.rank:
            return False
        if self.crisis_categories and category not in self.crisis_categories:
            return False
        return True


class ToolCatalog:
    """In-memory index of :class:`ToolMetadata`, keyed by tool name."""

    def __init__(self, items: list[ToolMetadata] | None = None) -> None:
        self._by_name: dict[str, ToolMetadata] = {}
        for meta in items or []:
            self.register(meta)

    def register(self, meta: ToolMetadata) -> None:
        if meta.name in self._by_name:
            raise ValueError(f"Tool metadata for '{meta.name}' already registered")
        self._by_name[meta.name] = meta

    def get(self, name: str) -> ToolMetadata:
        try:
            return self._by_name[name]
        except KeyError:
            raise KeyError(f"No catalog metadata for tool '{name}'") from None

    def all(self) -> list[ToolMetadata]:
        return list(self._by_name.values())

    def names(self) -> list[str]:
        return list(self._by_name)

    def __contains__(self, name: object) -> bool:
        return name in self._by_name

    def __len__(self) -> int:
        return len(self._by_name)


@runtime_checkable
class ResultCache(Protocol):
    """Port for a tool-result cache (adapter lives in :mod:`cache`)."""

    def get(self, key: str) -> ToolResult[Any] | None: ...

    def set(self, key: str, value: ToolResult[Any]) -> None: ...


class ToolGateway:
    """Resilient, optionally-cached facade over an :class:`mcp_core.MCPClient`.

    Args:
        client: transport exposing the tools (real or mock).
        catalog: metadata used to tell READ tools (cacheable) from WRITE tools.
        executor: shared resilience harness; a default one is created if omitted.
        cache: optional READ-result cache implementing :class:`ResultCache`.

    Returns from :meth:`call`: always a :class:`mcp_core.ToolResult` — success or
    a structured failure. This method never raises for tool-level problems.
    """

    def __init__(
        self,
        client: MCPClient,
        catalog: ToolCatalog,
        *,
        executor: ResilientExecutor | None = None,
        cache: ResultCache | None = None,
    ) -> None:
        self._client = client
        self._catalog = catalog
        self._executor = executor or ResilientExecutor()
        self._cache = cache

    @property
    def catalog(self) -> ToolCatalog:
        return self._catalog

    async def list_specs(self) -> list[ToolSpec]:
        """Discover the tools exposed by the underlying client."""
        return await self._client.list_tools()

    def _is_cacheable(self, name: str) -> bool:
        if self._cache is None or name not in self._catalog:
            return False
        return self._catalog.get(name).side_effect is SideEffect.READ

    async def call(self, name: str, args: Mapping[str, Any], ctx: Any) -> ToolResult[Any]:
        """Invoke ``name`` through the resilience stack, caching idempotent reads."""
        cacheable = self._is_cacheable(name)
        key: str | None = None
        if cacheable:
            from .cache import make_cache_key

            key = make_cache_key(name, args)
            cached = self._cache.get(key)  # type: ignore[union-attr]
            if cached is not None:
                return cached

        result = await self._executor.call(
            lambda: self._client.call_tool(name, args, ctx), tool_name=name
        )

        if cacheable and key is not None and result.ok:
            self._cache.set(key, result)  # type: ignore[union-attr]
        return result


def build_default_catalog() -> ToolCatalog:
    """Catalog metadata for the mock tools in :mod:`mcp_clients`.

    Tool names must match the ``ToolSpec.name`` values declared there; the test
    suite asserts the catalog covers every exposed tool.
    """
    food_safety = frozenset({CrisisCategory.FOOD_SAFETY, CrisisCategory.PRODUCT_QUALITY})
    return ToolCatalog(
        [
            ToolMetadata(
                name="qa.get_lab_report",
                category=ToolCategory.QUALITY_LAB,
                required_permission="qa:read",
                crisis_categories=food_safety,
                description="Quality-lab pathogen report for a production line.",
            ),
            ToolMetadata(
                name="production.get_status",
                category=ToolCategory.PRODUCTION,
                required_permission="production:read",
                description="Current production-line status snapshot.",
            ),
            ToolMetadata(
                name="inventory.get_snapshot",
                category=ToolCategory.INVENTORY,
                required_permission="inventory:read",
                description="Stock position for a SKU.",
            ),
            ToolMetadata(
                name="batch.trace",
                category=ToolCategory.BATCH_TRACE,
                required_permission="batch:read",
                crisis_categories=food_safety,
                description="Trace a batch id to line, shipments and SKUs.",
            ),
            ToolMetadata(
                name="chat.send_message",
                category=ToolCategory.INTERNAL_CHAT,
                side_effect=SideEffect.WRITE,
                required_permission="chat:write",
                description="Send an internal-chat message.",
            ),
            ToolMetadata(
                name="portal.post_announcement",
                category=ToolCategory.STAFF_PORTAL,
                side_effect=SideEffect.WRITE,
                required_permission="portal:write",
                min_severity=Severity.MODERATE,
                description="Publish a staff-portal announcement.",
            ),
            ToolMetadata(
                name="audit.append",
                category=ToolCategory.AUDIT,
                side_effect=SideEffect.WRITE,
                required_permission="audit:write",
                description="Append an event to the immutable audit log.",
            ),
        ]
    )


__all__ = [
    "ToolCategory",
    "ToolMetadata",
    "ToolCatalog",
    "ResultCache",
    "ToolGateway",
    "build_default_catalog",
]
