"""Mock MCP clients and tools for the COO Agent support layers.

Lets the whole COO pipeline run and be tested **without any real backing
service**. Each mock tool implements :class:`mcp_core.BaseTool`, so it inherits
the timing + uniform-error-capture guarantees and always returns a structured
:class:`mcp_core.ToolResult` wrapping a typed ``packages.schemas`` payload
(never a raw ``dict``).

The tools contain **no business logic** — they only fetch/emit data from an
in-memory :class:`MockBackend`. Decisions belong to the orchestrator.

Failure injection (for resilience / edge-case tests) lives on the backend:
- ``fail_tools`` -> tool raises :class:`ToolUnavailableError` (retryable).
- ``latency_seconds`` -> tool awaits a delay (to trigger timeouts).

Use :func:`build_mock_client` to get a ready :class:`mcp_core.MCPClient`, or
:func:`build_salmonella_backend` for the HappyTuna Line-A scenario defaults.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping

from mcp_core import (
    BaseTool,
    LocalMCPClient,
    MCPClient,
    SideEffect,
    ToolContext,
    ToolRegistry,
    ToolSpec,
)
from mcp_core.errors import ToolExecutionError, ToolUnavailableError, ToolValidationError
from schemas import (
    AnnouncementReceipt,
    AuditAck,
    BatchTraceResult,
    InventorySnapshot,
    LabReport,
    LabTestOutcome,
    MessageReceipt,
    StatusSnapshot,
    new_id,
    utcnow,
)


@dataclass
class MockBackend:
    """In-memory data source shared by the mock tools.

    Populate the maps to control what each read tool returns; add a tool name to
    ``fail_tools`` to force a transient failure, or to ``latency_seconds`` to
    simulate a slow backend for timeout tests.
    """

    lab_reports: dict[str, LabReport] = field(default_factory=dict)  # keyed by production line
    inventory: dict[str, InventorySnapshot] = field(default_factory=dict)  # keyed by sku
    batches: dict[str, BatchTraceResult] = field(default_factory=dict)  # keyed by batch id
    production: StatusSnapshot = field(default_factory=StatusSnapshot)
    fail_tools: set[str] = field(default_factory=set)
    latency_seconds: dict[str, float] = field(default_factory=dict)
    _audit_seq: int = 0

    async def gate(self, tool_name: str) -> None:
        """Apply simulated latency and forced-failure before a tool produces data."""
        delay = self.latency_seconds.get(tool_name, 0.0)
        if delay > 0:
            await asyncio.sleep(delay)
        if tool_name in self.fail_tools:
            raise ToolUnavailableError(
                f"Mock backend for '{tool_name}' is unavailable",
                details={"tool": tool_name},
            )

    def next_audit_sequence(self) -> int:
        self._audit_seq += 1
        return self._audit_seq


class _MockTool(BaseTool):
    """Common scaffolding: apply backend gating, then delegate to ``_produce``."""

    def __init__(self, backend: MockBackend) -> None:
        self._backend = backend

    async def _run(self, args: dict[str, Any], ctx: ToolContext) -> Any:
        await self._backend.gate(self.spec.name)
        return await self._produce(args, ctx)

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> Any:  # pragma: no cover
        raise NotImplementedError


class QualityLabTool(_MockTool):
    """Read a quality-lab report for a production line."""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="qa.get_lab_report",
            description="Fetch the latest quality-lab pathogen report for a production line.",
            input_schema={
                "type": "object",
                "properties": {"production_line": {"type": "string"}},
                "required": ["production_line"],
            },
            side_effect=SideEffect.READ,
            required_permission="qa:read",
        )

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> LabReport:
        line = args.get("production_line")
        if not line:
            raise ToolValidationError("production_line is required", details={"args": dict(args)})
        report = self._backend.lab_reports.get(line)
        if report is None:
            raise ToolExecutionError(
                f"No lab report available for line '{line}'", details={"production_line": line}
            )
        return report


class ProductionStatusTool(_MockTool):
    """Read the current production-line status snapshot."""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="production.get_status",
            description="Return the current status of all production lines and key metrics.",
            input_schema={"type": "object", "properties": {}},
            side_effect=SideEffect.READ,
            required_permission="production:read",
        )

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> StatusSnapshot:
        return self._backend.production


class InventoryTool(_MockTool):
    """Read the stock position for a SKU."""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="inventory.get_snapshot",
            description="Fetch on-hand and in-transit stock for a SKU across warehouses.",
            input_schema={
                "type": "object",
                "properties": {"sku": {"type": "string"}},
                "required": ["sku"],
            },
            side_effect=SideEffect.READ,
            required_permission="inventory:read",
        )

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> InventorySnapshot:
        sku = args.get("sku")
        if not sku:
            raise ToolValidationError("sku is required", details={"args": dict(args)})
        snapshot = self._backend.inventory.get(sku)
        if snapshot is None:
            raise ToolExecutionError(f"No inventory record for sku '{sku}'", details={"sku": sku})
        return snapshot


class BatchTraceTool(_MockTool):
    """Trace a batch id to its line, shipments, and affected SKUs."""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="batch.trace",
            description="Map a batch id to its production line, shipment destinations and SKUs.",
            input_schema={
                "type": "object",
                "properties": {"batch_id": {"type": "string"}},
                "required": ["batch_id"],
            },
            side_effect=SideEffect.READ,
            required_permission="batch:read",
        )

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> BatchTraceResult:
        batch_id = args.get("batch_id")
        if not batch_id:
            raise ToolValidationError("batch_id is required", details={"args": dict(args)})
        trace = self._backend.batches.get(batch_id)
        if trace is None:
            raise ToolExecutionError(
                f"Batch id '{batch_id}' not found in traceability system",
                details={"batch_id": batch_id},
            )
        return trace


class SendChatMessageTool(_MockTool):
    """Send a message to an internal-chat channel (WRITE)."""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="chat.send_message",
            description="Post a message to an internal-chat channel.",
            input_schema={
                "type": "object",
                "properties": {
                    "channel": {"type": "string"},
                    "body": {"type": "string"},
                    "to": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["channel", "body"],
            },
            side_effect=SideEffect.WRITE,
            required_permission="chat:write",
        )

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> MessageReceipt:
        channel = args.get("channel")
        body = args.get("body")
        if not channel or not body:
            raise ToolValidationError(
                "channel and body are required", details={"args": dict(args)}
            )
        return MessageReceipt(
            message_id=new_id("msg"),
            channel=channel,
            delivered_to=list(args.get("to", []) or []),
        )


class PostAnnouncementTool(_MockTool):
    """Post a staff-portal announcement (WRITE)."""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="portal.post_announcement",
            description="Publish an announcement to the staff portal.",
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                    "audience_size": {"type": "integer"},
                },
                "required": ["title", "body"],
            },
            side_effect=SideEffect.WRITE,
            required_permission="portal:write",
        )

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> AnnouncementReceipt:
        if not args.get("title") or not args.get("body"):
            raise ToolValidationError("title and body are required", details={"args": dict(args)})
        return AnnouncementReceipt(
            announcement_id=new_id("ann"),
            audience_size=int(args.get("audience_size", 0) or 0),
        )


class AppendAuditTool(_MockTool):
    """Append an event to the immutable audit log (WRITE)."""

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(
            name="audit.append",
            description="Append a structured event to the immutable audit log.",
            input_schema={
                "type": "object",
                "properties": {
                    "event_id": {"type": "string"},
                    "payload": {"type": "object"},
                },
                "required": ["payload"],
            },
            side_effect=SideEffect.WRITE,
            required_permission="audit:write",
        )

    async def _produce(self, args: dict[str, Any], ctx: ToolContext) -> AuditAck:
        if "payload" not in args:
            raise ToolValidationError("payload is required", details={"args": dict(args)})
        return AuditAck(
            event_id=args.get("event_id") or new_id("evt"),
            sequence=self._backend.next_audit_sequence(),
        )


def build_mock_tools(backend: MockBackend) -> list[BaseTool]:
    """Instantiate every mock tool against a shared backend."""
    return [
        QualityLabTool(backend),
        ProductionStatusTool(backend),
        InventoryTool(backend),
        BatchTraceTool(backend),
        SendChatMessageTool(backend),
        PostAnnouncementTool(backend),
        AppendAuditTool(backend),
    ]


def build_mock_registry(backend: MockBackend) -> ToolRegistry:
    """Build a :class:`mcp_core.ToolRegistry` populated with the mock tools."""
    return ToolRegistry(list(build_mock_tools(backend)))


def build_mock_client(backend: MockBackend | None = None) -> MCPClient:
    """Build an in-process :class:`mcp_core.MCPClient` over the mock tools."""
    return LocalMCPClient(build_mock_registry(backend or MockBackend()))


def build_salmonella_backend() -> MockBackend:
    """Preload the HappyTuna Line-A salmonella scenario defaults."""
    line = "LINE_A"
    sku = "HT-TUNA-185G"
    batch = "B-2026-0715-A"
    now = utcnow()
    return MockBackend(
        lab_reports={
            line: LabReport(
                report_id=new_id("lab"),
                production_line=line,
                pathogen="Salmonella",
                outcome=LabTestOutcome.POSITIVE,
                sampled_at=now,
                notes="Positive salmonella culture on Line A sample.",
            )
        },
        inventory={
            sku: InventorySnapshot(
                sku=sku,
                on_hand_units=48_000,
                in_transit_units=12_000,
                warehouses={"WH_NORTH": 30_000, "WH_SOUTH": 18_000},
            )
        },
        batches={
            batch: BatchTraceResult(
                batch_id=batch,
                production_line=line,
                produced_at=now,
                shipped_to=["Retailer_A", "Retailer_B"],
                affected_skus=[sku],
                units_estimated=60_000,
            )
        },
        production=StatusSnapshot(
            line_status={line: "RUNNING", "LINE_B": "RUNNING"},
            open_incidents=1,
            metrics={"throughput_units_per_hour": 5_000.0},
        ),
    )


__all__ = [
    "MockBackend",
    "QualityLabTool",
    "ProductionStatusTool",
    "InventoryTool",
    "BatchTraceTool",
    "SendChatMessageTool",
    "PostAnnouncementTool",
    "AppendAuditTool",
    "build_mock_tools",
    "build_mock_registry",
    "build_mock_client",
    "build_salmonella_backend",
]
