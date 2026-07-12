"""Retriever — the query surface of the RAG layer.

Combines an :class:`~rag.embeddings.Embedder` and a
:class:`~rag.vector_store.VectorStore` into a simple API: add knowledge, then
retrieve the most relevant chunks for a query. Handles the empty-store and
no-match cases gracefully (returns ``[]``), which the "RAG returns no documents"
edge case depends on.

The retriever holds **no** decision logic — it returns ranked evidence chunks;
what to do with them is the orchestrator's call.
"""

from __future__ import annotations

from uuid import uuid4
from typing import Iterable

from .embeddings import Embedder
from .vector_store import Document, SearchResult, VectorStore


class Retriever:
    """Embeds queries/documents and retrieves by similarity.

    Args:
        embedder: text -> vector encoder.
        store: vector store backing the corpus.
        top_k: default number of results.
        min_score: default minimum similarity to include a result.
    """

    def __init__(
        self,
        embedder: Embedder,
        store: VectorStore,
        *,
        top_k: int = 5,
        min_score: float = 0.0,
    ) -> None:
        if top_k < 1:
            raise ValueError("top_k must be >= 1")
        self._embedder = embedder
        self._store = store
        self._top_k = top_k
        self._min_score = min_score

    def add_documents(self, documents: list[Document]) -> list[str]:
        """Embed and store pre-built documents; returns their ids."""
        if not documents:
            return []
        embeddings = self._embedder.embed([doc.text for doc in documents])
        self._store.add(documents, embeddings)
        return [doc.id for doc in documents]

    def add_texts(
        self,
        texts: Iterable[str],
        *,
        metadatas: list[dict] | None = None,
        ids: list[str] | None = None,
    ) -> list[str]:
        """Convenience: build :class:`Document` objects from raw texts and store them."""
        texts = list(texts)
        metadatas = metadatas or [{} for _ in texts]
        ids = ids or [f"doc_{uuid4().hex[:12]}" for _ in texts]
        if not (len(texts) == len(metadatas) == len(ids)):
            raise ValueError("texts, metadatas and ids must be the same length")
        docs = [
            Document(id=i, text=t, metadata=m)
            for i, t, m in zip(ids, texts, metadatas)
        ]
        return self.add_documents(docs)

    def retrieve(
        self,
        query: str,
        *,
        top_k: int | None = None,
        min_score: float | None = None,
    ) -> list[SearchResult]:
        """Return ranked results for ``query`` above the score threshold.

        Returns ``[]`` when the store is empty or nothing clears ``min_score``.
        """
        if self._store.count() == 0:
            return []
        k = top_k if top_k is not None else self._top_k
        threshold = min_score if min_score is not None else self._min_score
        query_vec = self._embedder.embed_one(query)
        results = self._store.search(query_vec, k)
        return [r for r in results if r.score >= threshold]

    def is_empty(self) -> bool:
        return self._store.count() == 0


__all__ = ["Retriever"]
