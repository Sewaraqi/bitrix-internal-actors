# `rag` — Retrieval-Augmented Generation Layer

## What this section is about
Retrieval over internal knowledge — SOPs, recall procedures, policies, past
incidents — so the agent can ground decisions in documented guidance. It is
**pluggable and runs offline by default** (no model download, deterministic),
and upgrades to Chroma / FastEmbed automatically when they are installed.

## Files

| File | What it does / for what |
|------|--------------------------|
| `embeddings.py` | `Embedder` contract + `HashingEmbedder` (offline, deterministic, dependency-free — used by default) + optional `FastEmbedEmbedder` for semantic embeddings. |
| `vector_store.py` | `Document` / `SearchResult` models, `VectorStore` contract, `InMemoryVectorStore` (cosine similarity, default) and optional `ChromaVectorStore` (persistent). |
| `retriever.py` | `Retriever` — `add_texts` / `add_documents` and `retrieve(query, top_k, min_score)`. Returns `[]` gracefully for an empty store or no matches. |
| `__init__.py` | `build_retriever(...)`, `COO_KNOWLEDGE_BASE`, and `seed_default_knowledge()` (loads a small food-safety SOP corpus). |

## What we did
- Built the offline default stack (hashing embedder + in-memory store) plus
  optional adapters for Chroma and FastEmbed guarded behind lazy imports.
- Seeded a food-safety knowledge base so the salmonella scenario retrieves the
  right SOP out of the box.

## Input / Output / Exceptions
- **Input:** texts/documents to index; a query string to retrieve.
- **Output:** `list[SearchResult]` (document + similarity score), highest first.
- **Exceptions:** `ImportError` only if you explicitly select Chroma/FastEmbed
  without installing them (`build_retriever` falls back to in-memory).

## Note
`chromadb` is the intended vector DB but is not yet in `requirements.txt`; RAG
runs in-memory until it is added, then `VECTOR_DB=chroma` just works.
