"""Central configuration for the COO Agent support layers.

Single source of truth for every tunable value the Tools, Evidence, Guardrails,
RAG, and Observability layers rely on. Nothing downstream hardcodes a timeout,
threshold, path, or model name — it reads it from here.

Design:
- Secrets / infra (LLM endpoint, vector store path) reuse the flat env names
  already declared in ``.env.example`` (``LLM_*``, ``VECTOR_DB``, ``CHROMA_PATH``).
- Operational tuning (resilience, tool cache, RAG retrieval, observability) has
  safe defaults and can be overridden with the ``COO_`` prefix using a double
  underscore for nesting, e.g. ``COO_RESILIENCE__TIMEOUT_SECONDS=5``.

Usage::

    from app.config.settings import get_settings

    settings = get_settings()
    timeout = settings.resilience.timeout_seconds

``get_settings`` is cached, so the environment is read once per process. Tests
that need a different configuration should call ``get_settings.cache_clear()``
or construct :class:`Settings` directly with explicit overrides.
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ResilienceSettings(BaseSettings):
    """Defaults for the MCP resilience harness (timeout / retry / breaker).

    Overridable via ``COO_RESILIENCE__<FIELD>`` environment variables.
    """

    model_config = SettingsConfigDict(env_prefix="COO_RESILIENCE__", extra="ignore")

    timeout_seconds: float = Field(default=10.0, gt=0.0)
    max_retries: int = Field(default=2, ge=0)
    retry_base_delay_seconds: float = Field(default=0.2, ge=0.0)
    retry_max_delay_seconds: float = Field(default=5.0, ge=0.0)
    retry_jitter: bool = True
    breaker_failure_threshold: int = Field(default=5, ge=1)
    breaker_reset_timeout_seconds: float = Field(default=30.0, gt=0.0)
    breaker_half_open_max_calls: int = Field(default=1, ge=1)


class ToolSettings(BaseSettings):
    """Defaults for the Tools integration layer (selection + caching)."""

    model_config = SettingsConfigDict(env_prefix="COO_TOOLS__", extra="ignore")

    cache_enabled: bool = True
    cache_ttl_seconds: float = Field(default=60.0, ge=0.0)
    cache_max_entries: int = Field(default=512, ge=1)
    max_parallel_calls: int = Field(default=8, ge=1)


class RagSettings(BaseSettings):
    """Retrieval configuration and vector-store selection.

    ``vector_db`` / ``chroma_path`` reuse the flat env names from
    ``.env.example``; the rest are ``COO_RAG__`` overridable retrieval knobs.
    """

    model_config = SettingsConfigDict(extra="ignore")

    vector_db: str = Field(default="memory", validation_alias="VECTOR_DB")
    chroma_path: str = Field(default=".chroma", validation_alias="CHROMA_PATH")
    collection: str = Field(default="coo_knowledge", validation_alias="COO_RAG__COLLECTION")
    top_k: int = Field(default=5, ge=1, validation_alias="COO_RAG__TOP_K")
    min_score: float = Field(default=0.0, ge=0.0, le=1.0, validation_alias="COO_RAG__MIN_SCORE")
    embedding_model: str = Field(
        default="BAAI/bge-small-en-v1.5", validation_alias="COO_RAG__EMBEDDING_MODEL"
    )


class ObservabilitySettings(BaseSettings):
    """Logging / metrics / tracing configuration."""

    model_config = SettingsConfigDict(env_prefix="COO_OBS__", extra="ignore")

    service_name: str = "coo_agent"
    log_level: str = "INFO"
    json_logs: bool = True
    trace_enabled: bool = False
    metrics_enabled: bool = True


class LLMSettings(BaseSettings):
    """LLM endpoint configuration (NVIDIA NIM, OpenAI-compatible)."""

    model_config = SettingsConfigDict(env_prefix="LLM_", extra="ignore")

    base_url: str = ""
    api_key: str = ""
    model: str = ""
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)


class Settings(BaseModel):
    """Aggregated application settings.

    Composed of independent setting groups so each layer depends only on the
    slice it needs. Construct directly (with keyword overrides) in tests, or use
    :func:`get_settings` in application code.
    """

    environment: str = Field(default="dev")
    resilience: ResilienceSettings = Field(default_factory=ResilienceSettings)
    tools: ToolSettings = Field(default_factory=ToolSettings)
    rag: RagSettings = Field(default_factory=RagSettings)
    observability: ObservabilitySettings = Field(default_factory=ObservabilitySettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide :class:`Settings`, reading the environment once.

    Cached: call ``get_settings.cache_clear()`` in tests to force a re-read.
    """
    return Settings()
