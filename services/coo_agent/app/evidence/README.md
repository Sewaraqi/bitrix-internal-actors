# `app/evidence` — Evidence Layer

## What this section is about
The reliable, attributable substrate every decision rests on. It turns tool
results into traceable evidence, deduplicates, ranks, compresses, and detects
contradictions — **without ever losing a source or guessing a winner**.

## Files

| File | What it does / for what |
|------|--------------------------|
| `provenance.py` | Builds `Provenance` and maps a **successful** `ToolResult` → `EvidenceItem` (`evidence_from_tool_result`). This is the single place that adds meaning/confidence/chain-of-custody, keeping tools logic-free. Provenance is only ever appended to. |
| `manager.py` | `EvidenceManager` — stores evidence, **deduplicates** identical observations while merging their provenance (duplicate events don't bloat), ranks by `confidence * reliability`, compiles `EvidenceBundle`s, and `mark_conflicts()` (tags, non-destructive). |
| `compressor.py` | `EvidenceCompressor` — token-bounded, ranked summary where **every line references its evidence id**; dropped ids are reported (never lost). No invented content. |
| `conflict_resolver.py` | `ConflictResolver` — detects contradictions (e.g. lab POSITIVE vs an audit "pass") and returns a `ConflictReport`. It **marks and forwards** to the Risk layer; it never picks a side or changes confidence. |
| `__init__.py` | Public surface for the whole layer. |

## What we did
- Implemented the tool-result → evidence mapping with full provenance.
- Built dedup+merge, strength ranking, traceable compression, and conflict
  detection (with a pluggable verdict extractor).
- Kept `confidence` (claim strength) and `reliability` (source trust) separate.

## Input / Output / Exceptions
- **Input:** successful `ToolResult`s or hand-built `EvidenceItem`s.
- **Output:** `EvidenceItem` / `EvidenceBundle` / `CompressedEvidence` / `ConflictReport`.
- **Exceptions:** `evidence_from_tool_result` raises `ValueError` on a failed result.
