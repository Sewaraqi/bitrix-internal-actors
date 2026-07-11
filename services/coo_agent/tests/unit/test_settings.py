"""Unit tests for Settings and environment overrides."""

from __future__ import annotations

from app.config import Settings, get_settings


def test_defaults_are_sane():
    s = Settings()
    assert s.resilience.timeout_seconds > 0
    assert s.resilience.max_retries >= 0
    assert s.tools.cache_ttl_seconds >= 0
    assert s.rag.top_k >= 1
    assert s.observability.service_name == "coo_agent"


def test_env_override_nested(monkeypatch):
    monkeypatch.setenv("COO_RESILIENCE__TIMEOUT_SECONDS", "3.5")
    monkeypatch.setenv("COO_RESILIENCE__MAX_RETRIES", "7")
    get_settings.cache_clear()
    s = get_settings()
    assert s.resilience.timeout_seconds == 3.5
    assert s.resilience.max_retries == 7


def test_rag_reads_flat_env(monkeypatch):
    monkeypatch.setenv("VECTOR_DB", "chroma")
    monkeypatch.setenv("CHROMA_PATH", "/tmp/chroma")
    s = Settings()
    assert s.rag.vector_db == "chroma"
    assert s.rag.chroma_path == "/tmp/chroma"


def test_llm_reads_prefixed_env(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "meta/llama-3.1-8b-instruct")
    monkeypatch.setenv("LLM_TEMPERATURE", "0.2")
    s = Settings()
    assert s.llm.model == "meta/llama-3.1-8b-instruct"
    assert s.llm.temperature == 0.2
