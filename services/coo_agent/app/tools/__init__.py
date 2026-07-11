"""COO Agent Tools layer — safe, resilient integration with MCP tools.

Public surface:
- Mock backend & clients (:mod:`mcp_clients`) so the agent runs without real
  services.
- Catalog + resilient gateway (:mod:`registry`).
- TTL result cache (:mod:`cache`).
- Dynamic tool selection (:mod:`selector`).

Use :func:`build_tool_stack` to assemble a ready-to-use gateway + selector from
:class:`Settings`, defaulting to the HappyTuna salmonella mock backend.
"""

from __future__ import annotations

from mcp_core.resilience import ResilientExecutor, policy_from_settings

from app.config import Settings, get_settings

from .cache import TTLResultCache, make_cache_key
from .mcp_clients import (
    MockBackend,
    build_mock_client,
    build_salmonella_backend,
)
from .registry import (
    ResultCache,
    ToolCatalog,
    ToolCategory,
    ToolGateway,
    ToolMetadata,
    build_default_catalog,
)
from .selector import SelectionContext, ToolSelector


def build_tool_stack(
    *,
    backend: MockBackend | None = None,
    settings: Settings | None = None,
) -> tuple[ToolGateway, ToolSelector]:
    """Assemble a resilient, cached :class:`ToolGateway` and a :class:`ToolSelector`.

    Args:
        backend: mock data/failure source; defaults to the salmonella scenario.
        settings: configuration; defaults to :func:`app.config.get_settings`.

    Returns:
        ``(gateway, selector)`` sharing one catalog.
    """
    settings = settings or get_settings()
    backend = backend if backend is not None else build_salmonella_backend()

    catalog = build_default_catalog()
    client = build_mock_client(backend)
    executor = ResilientExecutor(policy_from_settings(settings.resilience))
    cache = (
        TTLResultCache(
            ttl_seconds=settings.tools.cache_ttl_seconds,
            max_entries=settings.tools.cache_max_entries,
        )
        if settings.tools.cache_enabled
        else None
    )
    gateway = ToolGateway(client, catalog, executor=executor, cache=cache)
    selector = ToolSelector(catalog)
    return gateway, selector


__all__ = [
    # clients / backend
    "MockBackend",
    "build_mock_client",
    "build_salmonella_backend",
    # catalog + gateway
    "ToolCategory",
    "ToolMetadata",
    "ToolCatalog",
    "ToolGateway",
    "ResultCache",
    "build_default_catalog",
    # cache
    "TTLResultCache",
    "make_cache_key",
    # selection
    "SelectionContext",
    "ToolSelector",
    # wiring
    "build_tool_stack",
]
