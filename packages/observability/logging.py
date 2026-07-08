"""Structured logging for the COO Agent.

Provides JSON-formatted, context-bindable logs so every line is machine-parseable
and can be correlated by ``incident_id`` / ``trace_id`` during replay. Plain
text output is available for local development.

Usage::

    from observability.logging import configure_logging, get_logger, bind

    configure_logging(level="INFO", json_logs=True)
    log = bind(get_logger(__name__), incident_id="crisis_123")
    log.info("evidence.ingested", extra={"evidence_id": "evid_9"})
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any, TextIO

_RESERVED = set(logging.makeLogRecord({}).__dict__.keys()) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    """Renders a log record (plus any ``extra`` fields) as a single JSON object."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in _RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(
    *,
    level: str = "INFO",
    json_logs: bool = True,
    stream: TextIO | None = None,
) -> None:
    """Configure the root logger idempotently (safe to call more than once)."""
    root = logging.getLogger()
    root.setLevel(level.upper())
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(stream or sys.stderr)
    if json_logs:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
    root.addHandler(handler)


def get_logger(name: str) -> logging.Logger:
    """Return a named logger."""
    return logging.getLogger(name)


def bind(logger: logging.Logger, **context: Any) -> logging.LoggerAdapter:
    """Return an adapter that injects ``context`` into every record's extras."""

    class _ContextAdapter(logging.LoggerAdapter):
        def process(self, msg: Any, kwargs: Any) -> tuple[Any, Any]:
            extra = {**self.extra, **kwargs.get("extra", {})}
            kwargs["extra"] = extra
            return msg, kwargs

    return _ContextAdapter(logger, dict(context))


__all__ = ["JsonFormatter", "configure_logging", "get_logger", "bind"]
