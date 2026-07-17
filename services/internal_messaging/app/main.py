"""App factory — wires the store, registry, service, and transports together.

Defaults: `WallClock` + `NullPublisher` (local dev, no infra). Set `NTP_URL` to
use the world clock and `CHAT_BUS=redis` to publish `chat.message_posted` to
Redis Streams. Swap to `FixedClock` + `SeededIdFactory` (via `build_service`) for
a replayable run — no other change.

`create_app()` returns the REST FastAPI app (run with uvicorn). `build_service`
and `transport.mcp.tools.build_chat_client` give the in-process MCP door for
`mcp_core` agents.
"""
from __future__ import annotations

from fastapi import FastAPI

from services.internal_messaging.app.config import Settings, load_settings
from services.internal_messaging.domain.service import InternalMessagingService
from services.internal_messaging.domain.store import Store
from services.internal_messaging.integration.clock import (
    Clock,
    NtpClock,
    WallClock,
    http_time_fetcher,
)
from services.internal_messaging.integration.events import (
    BusPublisher,
    NullPublisher,
    Publisher,
    RedisStreamsBus,
)
from services.internal_messaging.integration.ids import IdFactory, UuidFactory
from services.internal_messaging.integration.identity import Registry, default_registry


def build_clock(settings: Settings) -> Clock:
    if settings.ntp_url:
        return NtpClock(http_time_fetcher(settings.ntp_url))
    return WallClock()


def build_publisher(settings: Settings) -> Publisher:
    if settings.bus == "redis":
        return BusPublisher(RedisStreamsBus(settings.redis_url))
    return NullPublisher()


def build_service(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
    ids: IdFactory | None = None,
    registry: Registry | None = None,
    publisher: Publisher | None = None,
) -> InternalMessagingService:
    settings = settings or load_settings()
    store = Store(settings.db_path, clock or build_clock(settings), ids or UuidFactory())
    return InternalMessagingService(
        store, registry or default_registry(), publisher or build_publisher(settings)
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    return create_rest_app_for(build_service(settings))


def create_rest_app_for(service: InternalMessagingService) -> FastAPI:
    # local import keeps FastAPI out of the import path for pure-domain/MCP use
    from services.internal_messaging.transport.rest.app import create_rest_app

    return create_rest_app(service)


app = create_app()
