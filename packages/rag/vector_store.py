"""Vector store abstraction for the RAG layer.

Declares the :class:`VectorStore` contract and a dependency-free
:class:`InMemoryVectorStore` (cosine similarity) used by default, so retrieval
works offline and deterministically. A :class:`ChromaVectorStore` adapter is
provided for persistence when ``chromadb`` is installed; it is optional and only
imported on demand.

Documents and results are typed models so callers never juggle raw tuples.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod

from pydantic import BaseModel, Field


class Document(BaseModel):
    """A retrievable unit of knowledge (an SOP chunk, policy, past incident)."""

    model_config = {"frozen": True}

    id: str
    text: str
    metadata: dict = Field(default_factory=dict)


class SearchResult(BaseModel):
    """A document plus its similarity score for a query, in ``[0, 1]``-ish range."""

    model_config = {"frozen": True}

    document: Document
    score: float


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two equal-length vectors (0 if either is zero)."""
    if len(a) != len(b):
        raise ValueError("vectors must have equal length")
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


class VectorStore(ABC):
    """Stores documents with embeddings and searches by vector similarity."""

    @abstractmethod
    def add(self, documents: list[Document], embeddings: list[list[float]]) -> None:
        """Add documents and their embeddings (parallel lists)."""

    @abstractmethod
    def search(self, embedding: list[float], top_k: int) -> list[SearchResult]:
        """Return up to ``top_k`` most similar documents, highest score first."""

    @abstractmethod
    def count(self) -> int:
        """Number of stored documents."""


class InMemoryVectorStore(VectorStore):
    """Simple in-process store using cosine similarity. Great for tests/offline."""

    def __init__(self) -> None:
        self._docs: list[Document] = []
        self._embeddings: list[list[float]] = []

    def add(self, documents: list[Document], embeddings: list[list[float]]) -> None:
        if len(documents) != len(embeddings):
            raise ValueError("documents and embeddings must be the same length")
        self._docs.extend(documents)
        self._embeddings.extend(embeddings)

    def search(self, embedding: list[float], top_k: int) -> list[SearchResult]:
        if top_k < 1:
            raise ValueError("top_k must be >= 1")
        scored = [
            SearchResult(document=doc, score=cosine_similarity(embedding, emb))
            for doc, emb in zip(self._docs, self._embeddings)
        ]
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:top_k]

    def count(self) -> int:
        return len(self._docs)


class ChromaVectorStore(VectorStore):
    """Persistent adapter over ``chromadb`` (opt-in).

    Raises:
        ImportError: if ``chromadb`` is not installed.
    """

    def __init__(self, *, path: str, collection: str) -> None:
        try:
            import chromadb
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise ImportError("ChromaVectorStore requires the 'chromadb' package") from exc
        self._client = chromadb.PersistentClient(path=path)
        self._collection = self._client.get_or_create_collection(collection)

    def add(self, documents: list[Document], embeddings: list[list[float]]) -> None:
        if not documents:
            return
        self._collection.add(
            ids=[doc.id for doc in documents],
            embeddings=embeddings,
            documents=[doc.text for doc in documents],
            metadatas=[doc.metadata or {} for doc in documents],
        )

    def search(self, embedding: list[float], top_k: int) -> list[SearchResult]:
        res = self._collection.query(query_embeddings=[embedding], n_results=top_k)
        results: list[SearchResult] = []
        ids = (res.get("ids") or [[]])[0]
        texts = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        for doc_id, text, meta, dist in zip(ids, texts, metas, dists):
            results.append(
                SearchResult(
                    document=Document(id=doc_id, text=text, metadata=meta or {}),
                    score=1.0 - float(dist),  # convert distance -> similarity
                )
            )
        return results

    def count(self) -> int:
        return self._collection.count()


__all__ = [
    "Document",
    "SearchResult",
    "cosine_similarity",
    "VectorStore",
    "InMemoryVectorStore",
    "ChromaVectorStore",
]
