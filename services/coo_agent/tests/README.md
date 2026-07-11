# `tests` — COO Agent Test Suite

## What this section is about
Lets us test the whole system **without any real MCP service**, and encodes the
project's crisis-scenario checklist. Runs offline and fast.

Result: **57 passed, 4 skipped**. Run with `python -m pytest` from the repo root.

## Structure

| Path | What it does / for what |
|------|--------------------------|
| `conftest.py` | Adds the `tests` dir to `sys.path` (so `mocks` is importable) and provides fixtures: `backend`, `tool_stack`, `gateway`, `selector`, `evidence`, `authorizer`, `input_policy`, `output_policy`, `retriever`. Clears the settings cache per test. |
| `mocks/backends.py` | Reusable scenario backends (`salmonella_backend`, `timeout_backend`, `unavailable_backend`, `negative_lab_backend`) and the `run()` async helper (`asyncio.run`, since `pytest-asyncio` isn't installed). |
| `unit/` | One file per layer: `test_resilience`, `test_tools`, `test_evidence`, `test_guardrails`, `test_rag_observability`, `test_settings`. |
| `integration/test_pipeline.py` | The read-only investigation flow: Tools → Evidence → RAG, asserting traceable evidence and relevant SOPs come out. Plus a partial-evidence (one tool down) test. |
| `crisis_scenarios/test_crisis_scenarios.py` | The scenario checklist: salmonella detected, conflicting QA vs Audit, tool timeout, tool unavailable, duplicate events, missing batch id, low-confidence broadening, unauthorized recall, human approval rejected, invalid MCP schema, RAG no documents. Scenarios owned by other workstreams (execution/rollback, worldstate replay/snapshot) are `skip`ped with the owning layer noted. |

## What we did
- Built shared fixtures + scenario mocks, then formalized every layer's checks
  into pytest (unit + integration + crisis scenarios).
- Drove async code with a `run()` helper since no async plugin is installed.

## How to run
```bash
python -m pytest              # all tests (config in pytest.ini)
python -m pytest -v           # verbose
python -m pytest -rs          # show skip reasons
python -m pytest -k evidence  # filter by name
```
