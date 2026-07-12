"""RAG layer — retrieval over internal knowledge (SOPs, policies, past incidents).

Public surface:
- :mod:`embeddings` — :class:`Embedder` + offline :class:`HashingEmbedder`.
- :mod:`vector_store` — :class:`VectorStore`, in-memory + optional Chroma.
- :mod:`retriever` — :class:`Retriever` query surface.

:func:`build_retriever` wires a retriever from plain parameters (kept free of any
service-specific config so ``packages`` never depends on ``services``).
:data:`COO_KNOWLEDGE_BASE` and :func:`seed_default_knowledge` provide a small
food-safety corpus so the salmonella scenario has SOPs to retrieve out of the box.
"""

from __future__ import annotations

from .embeddings import Embedder, FastEmbedEmbedder, HashingEmbedder
from .retriever import Retriever
from .vector_store import (
    ChromaVectorStore,
    Document,
    InMemoryVectorStore,
    SearchResult,
    VectorStore,
    cosine_similarity,
)


def build_retriever(
    *,
    vector_db: str = "memory",
    chroma_path: str = ".chroma",
    collection: str = "coo_knowledge",
    top_k: int = 5,
    min_score: float = 0.0,
    embedder: Embedder | None = None,
) -> Retriever:
    """Assemble a :class:`Retriever`.

    ``vector_db='chroma'`` uses a persistent Chroma store when available and
    falls back to in-memory if ``chromadb`` is not installed. The default
    embedder is the offline :class:`HashingEmbedder`.
    """
    embedder = embedder or HashingEmbedder()
    store: VectorStore
    if vector_db == "chroma":
        try:
            store = ChromaVectorStore(path=chroma_path, collection=collection)
        except ImportError:
            store = InMemoryVectorStore()
    else:
        store = InMemoryVectorStore()
    return Retriever(embedder, store, top_k=top_k, min_score=min_score)


#: Minimal food-safety knowledge base for the HappyTuna scenario.
COO_KNOWLEDGE_BASE: list[tuple[str, dict]] = [
    (
        "Salmonella response SOP: on a positive lab result, immediately place the "
        "affected production line on hold, quarantine the implicated batches, and "
        "trace shipments before any public communication.",
        {"doc_type": "sop", "topic": "salmonella"},
    ),
    (
        "Product recall procedure: recalls require CEO approval and regulator "
        "notification. Identify affected batches, estimate units in market, and "
        "prepare customer and retailer communications.",
        {"doc_type": "procedure", "topic": "recall"},
    ),
    (
        "Food safety policy: safety of consumers takes precedence over financial or "
        "reputational considerations. When evidence conflicts, escalate fail-safe.",
        {"doc_type": "policy", "topic": "food_safety"},
    ),
    (
        "Production continuity playbook: when a line is paused, reallocate staff to "
        "unaffected lines, reprioritize orders, and estimate downtime impact.",
        {"doc_type": "playbook", "topic": "continuity"},
    ),
    (
        "Regulator engagement: cooperate fully, disclose known facts promptly, and "
        "never withhold safety-relevant information from the regulator.",
        {"doc_type": "policy", "topic": "regulatory"},
    ),
]


def seed_default_knowledge(retriever: Retriever) -> list[str]:
    """Load :data:`COO_KNOWLEDGE_BASE` into ``retriever``; returns document ids."""
    texts = [text for text, _ in COO_KNOWLEDGE_BASE]
    metadatas = [meta for _, meta in COO_KNOWLEDGE_BASE]
    return retriever.add_texts(texts, metadatas=metadatas)


__all__ = [
    # embeddings
    "Embedder",
    "HashingEmbedder",
    "FastEmbedEmbedder",
    # vector store
    "Document",
    "SearchResult",
    "VectorStore",
    "InMemoryVectorStore",
    "ChromaVectorStore",
    "cosine_similarity",
    # retriever
    "Retriever",
    "build_retriever",
    # knowledge
    "COO_KNOWLEDGE_BASE",
    "seed_default_knowledge",
]
