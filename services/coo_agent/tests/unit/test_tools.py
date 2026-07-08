"""Unit tests for the Tools layer: gateway, cache, and dynamic selection."""

from __future__ import annotations

from mcp_core import ToolContext
from schemas import CrisisCategory, LabReport, Severity
from app.tools import (
    SelectionContext,
    ToolSelector,
    TTLResultCache,
    build_default_catalog,
    make_cache_key,
)

from mocks.backends import run


def _ctx() -> ToolContext:
    return ToolContext(caller_id="coo", caller_role="coo")


def test_read_tool_returns_typed_payload(gateway):
    result = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, _ctx()))
    assert result.ok
    assert isinstance(result.value, LabReport)
    assert result.value.outcome.value == "POSITIVE"


def test_missing_required_arg_is_structured_validation_error(gateway):
    result = run(gateway.call("inventory.get_snapshot", {}, _ctx()))
    assert result.failed
    assert result.error.code.value == "VALIDATION"


def test_cache_serves_read_after_backend_fails(backend, gateway):
    ctx = _ctx()
    first = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, ctx))
    assert first.ok
    backend.fail_tools.add("qa.get_lab_report")  # break the backend
    second = run(gateway.call("qa.get_lab_report", {"production_line": "LINE_A"}, ctx))
    assert second.ok  # served from cache


def test_cache_key_is_order_independent():
    assert make_cache_key("t", {"a": 1, "b": 2}) == make_cache_key("t", {"b": 2, "a": 1})


def test_ttl_cache_expires():
    clock = {"now": 0.0}
    cache = TTLResultCache(ttl_seconds=10.0, clock=lambda: clock["now"])
    from mcp_core import ToolResult

    cache.set("k", ToolResult.success("t", 1))
    assert cache.get("k") is not None
    clock["now"] = 11.0
    assert cache.get("k") is None


def test_selection_narrows_at_high_confidence():
    selector_ = ToolSelector(build_default_catalog())
    ctx = SelectionContext(
        category=CrisisCategory.FOOD_SAFETY, severity=Severity.HIGH, confidence=0.9
    )
    names = selector_.select_names(ctx)
    assert "qa.get_lab_report" in names and "batch.trace" in names
    assert "production.get_status" not in names  # generic pruned when confident
    assert all(not n.startswith(("chat.", "portal.", "audit.")) for n in names)


def test_selection_broadens_at_low_confidence(selector):
    ctx = SelectionContext(
        category=CrisisCategory.FOOD_SAFETY, severity=Severity.HIGH, confidence=0.3
    )
    names = selector.select_names(ctx)
    assert "production.get_status" in names and "inventory.get_snapshot" in names


def test_catalog_covers_every_exposed_tool(gateway):
    specs = run(gateway.list_specs())
    catalog = build_default_catalog()
    for spec in specs:
        assert spec.name in catalog, f"missing catalog metadata for {spec.name}"
