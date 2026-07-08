# `app/config` — Configuration

## What this section is about
The single source of truth for every tunable value the COO Agent uses. Nothing
elsewhere hardcodes a timeout, threshold, path, or model name — it reads it from
here. This enforces the project rule: **no hardcoding, all config via Settings.**

## Files

| File | What it does / for what |
|------|--------------------------|
| `settings.py` | Defines the `Settings` object and its groups: `ResilienceSettings` (timeouts, retries, breaker), `ToolSettings` (cache), `RagSettings` (vector DB, retrieval), `ObservabilitySettings` (logging/metrics), `LLMSettings` (NVIDIA NIM endpoint). Exposes `get_settings()` (cached). Reads env vars: operational tuning uses the `COO_` prefix with `__` nesting (e.g. `COO_RESILIENCE__TIMEOUT_SECONDS`), infra reuses the flat names from `.env.example` (`LLM_*`, `VECTOR_DB`, `CHROMA_PATH`). |
| `__init__.py` | Public surface — import `Settings` / `get_settings` from `app.config`. |

## What we did
- Built the layered settings model with `pydantic-settings`, validated defaults,
  and a cached accessor (`get_settings.cache_clear()` in tests to re-read env).
- Aligned infra fields with the existing `.env.example` so nothing was duplicated.

## Input / Output / Exceptions
- **Input:** environment variables (optional; safe defaults for all).
- **Output:** a validated `Settings` instance.
- **Exceptions:** `pydantic.ValidationError` on an invalid value.
