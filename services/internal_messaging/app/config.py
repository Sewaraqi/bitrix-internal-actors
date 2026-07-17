"""Configuration — env only (KB: config in one place).

Kept to stdlib `os.environ` so the service has no settings-framework dependency.

- CHAT_DB_PATH : SQLite location (default under the service's data/ dir)
- CHAT_PORT    : REST/MCP port
- NTP_URL      : world time service (tools.md). Unset → WallClock (local dev)
- CHAT_BUS     : "none" (default) | "redis" — event transport for chat.message_posted
- CHAT_REDIS_URL : Redis Streams url when CHAT_BUS=redis
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "chat.db"


@dataclass(frozen=True)
class Settings:
    db_path: str = os.environ.get("CHAT_DB_PATH", str(_DEFAULT_DB))
    port: int = int(os.environ.get("CHAT_PORT", "8080"))
    ntp_url: str | None = os.environ.get("NTP_URL") or None
    bus: str = os.environ.get("CHAT_BUS", "none")
    redis_url: str = os.environ.get("CHAT_REDIS_URL", "redis://localhost:6379/0")


def load_settings() -> Settings:
    return Settings()
