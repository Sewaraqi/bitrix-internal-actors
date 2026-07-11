"""COO Agent configuration package.

Exposes the composed :class:`Settings` and the cached :func:`get_settings`
accessor. Import configuration from here rather than reading environment
variables directly, so there is a single, testable configuration surface.
"""

from __future__ import annotations

from .settings import (
    LLMSettings,
    ObservabilitySettings,
    RagSettings,
    ResilienceSettings,
    Settings,
    ToolSettings,
    get_settings,
)

__all__ = [
    "Settings",
    "get_settings",
    "ResilienceSettings",
    "ToolSettings",
    "RagSettings",
    "ObservabilitySettings",
    "LLMSettings",
]
