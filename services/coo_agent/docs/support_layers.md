# COO Agent — Support Layers

This document specifies the **support layers** the COO Orchestrator relies on:
Tools, Evidence, Guardrails, RAG, Observability, plus the shared MCP Resilience
harness and Settings. Every public interface lists its **Input / Output /
Exceptions** so other workstreams can integrate against a stable contract.

> Design rules honored throughout: all cross-layer data uses `packages/schemas`
> (no free dicts); tools carry **no** business logic; nothing is hardcoded (all
> config via `Settings`); each layer depends only on layers below it (no import
> cycles); every component is unit-testable.

## Layer map

| Pipeline stage | Module |
|---|---|
| Config | `app/config` (`Settings`, `get_settings`) |
| MCP Resilience Harness | `packages/mcp_core/resilience` |
| Parallel MCP Investigation / Tool Pruning | `app/tools` |
| Evidence Manager | `app/evidence` |
| Input & Output Governance | `app/guardrails` |
| RAG | `packages/rag` |
| Audit & Observability | `packages/observability` |

---

## 1. Settings — `app/config`

`get_settings() -> Settings` (cached). Groups: `resilience`, `tools`, `rag`,
`observability`, `llm`.

- **Input:** environment variables. Operational tuning uses the `COO_` prefix
  with `__` nesting (e.g. `COO_RESILIENCE__TIMEOUT_SECONDS`). Infra reuses the
  flat names from `.env.example` (`LLM_*`, `VECTOR_DB`, `CHROMA_PATH`).
- **Output:** a validated `Settings` object.
- **Exceptions:** `pydantic.ValidationError` on invalid values.
- **Tests:** call `get_settings.cache_clear()` to re-read the environment.

## 2. MCP Resilience Harness — `mcp_core.resilience`

`ResilientExecutor(policy).call(call, *, tool_name) -> ToolResult`.
Nesting: **circuit breaker → retry(backoff) → timeout → tool call**.

- **Input:** a zero-arg coroutine returning `ToolResult`; a `tool_name`.
- **Output:** always a `ToolResult` (success or structured failure). Never
  raises for tool-level problems.
- **Behavior:** per-attempt timeout; retries only *retryable* failures
  (`TIMEOUT`/`UNAVAILABLE`/`RATE_LIMITED`) with capped, optionally-jittered
  backoff; a per-tool circuit opens after N consecutive failures and
  short-circuits with `UNAVAILABLE` until it half-opens.
- **Config:** `policy_from_settings(settings.resilience)`.
- **Testing seams:** injectable `sleep` (retry) and monotonic `clock` (breaker).

## 3. Tools — `app/tools`

Safe, resilient integration with MCP tools. Callers ask for a tool; they never
see how it works.

- `build_tool_stack(backend=None, settings=None) -> (ToolGateway, ToolSelector)`.
- `ToolGateway.call(name, args, ctx) -> ToolResult` — wraps every call in the
  resilience harness and serves idempotent **READ** results from a TTL cache.
  - **Input:** tool name, argument mapping, `ToolContext` (caller identity/role).
  - **Output:** `ToolResult[<typed schema payload>]` — e.g. `LabReport`,
    `StatusSnapshot`, `InventorySnapshot`, `BatchTraceResult`, `MessageReceipt`.
    Never a raw `dict`.
  - **Exceptions:** none across the boundary; failures are `ToolResult.failed`
    with an `ErrorCode` (`VALIDATION`, `TIMEOUT`, `UNAVAILABLE`, ...).
- `ToolSelector.select_names(SelectionContext) -> list[str]` — **Dynamic Tool
  Selection** by crisis category, severity, playbook tools, and confidence
  (narrows when confident, broadens when unsure; READ-only until
  `include_write=True`).
- **Mocks:** `MockBackend` + `build_salmonella_backend()`. Failure injection via
  `backend.fail_tools` (→ `UNAVAILABLE`) and `backend.latency_seconds` (→ timeouts).

## 4. Evidence — `app/evidence`

The reliable, attributable substrate for decisions.

- `evidence_from_tool_result(result, *, evidence_type, summary, source_system, ...)
  -> EvidenceItem`
  - **Input:** a **successful** `ToolResult`.
  - **Output:** an `EvidenceItem` with full `Provenance` (who / system / when /
    which tool) and separate `confidence` vs `reliability`.
  - **Exceptions:** `ValueError` if given a failed result.
- `EvidenceManager`
  - `add` / `ingest_tool_result` — stores; **deduplicates** identical
    observations and merges their provenance (duplicate events don't bloat).
  - `ranked()` — strongest first (`confidence * reliability`).
  - `bundle()` — `EvidenceBundle` (every claim carries an id).
  - `compress()` — token-bounded summary; **every line references its evidence
    id**; dropped ids are reported (never lost).
  - `detect_conflicts()` / `mark_conflicts()` — flags contradictions and
    **forwards** them (via `ConflictReport`) to the Risk layer; it never picks a
    side or alters confidence.

## 5. Guardrails — `app/guardrails`

- `validate_event` / `try_validate(model_cls, data)` — reject malformed input at
  the boundary (`ValidationOutcome`); raises `ValueError` on the strict path.
- `InputPolicy.assess(text) -> InputAssessment` — detects & neutralizes
  prompt-injection (redacts spans; marks `safe=False` on high-severity attempts).
- `OutputPolicy.assess/enforce(text)` — redacts secrets; **blocks** output that
  leaks internal state (ground truth, evaluation score, internal-only markers).
  `enforce` raises `PermissionError` when blocked.
- `Authorizer`
  - `authorize_tool(spec, ctx)` — role must hold the tool's `required_permission`.
  - `authorize_action(action, *, actor_role, approval=None)` — COO-autonomous
    actions run; **CEO-only actions require an `APPROVED` decision and cannot be
    bypassed** (rejected/absent approval → denied).

## 6. RAG — `packages/rag`

- `build_retriever(vector_db=..., top_k=..., ...) -> Retriever` (offline
  `HashingEmbedder` + `InMemoryVectorStore` by default; optional Chroma /
  FastEmbed when installed).
- `Retriever.add_texts/add_documents`, `retrieve(query, top_k, min_score) ->
  list[SearchResult]` — returns `[]` for empty store / no matches.
- `seed_default_knowledge(retriever)` — loads the food-safety SOP corpus.

## 7. Observability — `packages/observability`

- `configure_logging`, `get_logger`, `bind(logger, **context)` — structured JSON
  logs, context-bindable by `incident_id` / `trace_id`.
- `MetricsRegistry` — counters / gauges / histograms; `snapshot()` is plain data.
- `Tracer.span(name, **attrs)` — nested execution-span tree; `root().to_dict()`.
- `CostTracker.record(...)`, `total_cost()`, `by_component()` — the cost tree.

---

## Running the tests

```bash
pip install -r requirements.txt
python -m pytest            # config in pytest.ini
```

- `tests/unit` — one file per layer.
- `tests/integration` — the tool → evidence → RAG investigation flow.
- `tests/crisis_scenarios` — the scenario checklist. Scenarios owned by other
  workstreams (execution/rollback, worldstate replay/snapshot) are `skip`ped
  with the owning layer noted.
- `tests/mocks` — reusable scenario backends and the `run()` async helper
  (async tests use `asyncio.run` since `pytest-asyncio` is not installed).

## Notes / open items

- **Chroma** is the intended vector DB but is not yet in `requirements.txt`; the
  RAG layer runs in-memory by default and upgrades to Chroma automatically once
  installed (`VECTOR_DB=chroma`).
- The existing `docs/*.md` (architecture, decision_flow, ...) were saved with a
  stray `cat <<'EOF'` shell wrapper as literal text — worth cleaning separately.
