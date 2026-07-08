"""Embeddings for the RAG layer.

Defines the :class:`Embedder` contract plus a dependency-free, deterministic
:class:`HashingEmbedder` used by default. The hashing embedder is offline and
stable (no model download, identical vectors across runs), which keeps tests
fast and reproducible — a core requirement of the research platform.

A :class:`FastEmbedEmbedder` adapter is provided for higher-quality semantic
embeddings when the ``fastembed`` package and its model are available; it is
opt-in so importing this module never triggers a model download.
"""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> list[str]:
    return _TOKEN_RE.findall(text.lower())


def _l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(component * component for component in vector))
    if norm == 0.0:
        return vector
    return [component / norm for component in vector]


class Embedder(ABC):
    """Turns text into fixed-length vectors."""

    @property
    @abstractmethod
    def dim(self) -> int:
        """Dimensionality of the produced vectors."""

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts."""

    def embed_one(self, text: str) -> list[float]:
        """Embed a single text (convenience over :meth:`embed`)."""
        return self.embed([text])[0]


class HashingEmbedder(Embedder):
    """Deterministic bag-of-tokens hashing embedding (offline, no deps).

    Each token is hashed to a bucket; a secondary hash bit sets the sign. The
    result is L2-normalized so dot product equals cosine similarity. It captures
    lexical overlap — enough for retrieving the right SOP by keyword — without
    any external model.
    """

    def __init__(self, dim: int = 256) -> None:
        if dim < 8:
            raise ValueError("dim must be >= 8")
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self._dim
        for token in _tokenize(text):
            digest = hashlib.md5(token.encode("utf-8")).digest()
            bucket = int.from_bytes(digest[:4], "big") % self._dim
            sign = 1.0 if digest[4] & 1 else -1.0
            vector[bucket] += sign
        return _l2_normalize(vector)


class FastEmbedEmbedder(Embedder):
    """Semantic embeddings via the ``fastembed`` package (opt-in).

    Raises:
        ImportError: if ``fastembed`` is not installed.
    """

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:  # pragma: no cover - depends on optional install
            raise ImportError(
                "FastEmbedEmbedder requires the 'fastembed' package"
            ) from exc
        self._model = TextEmbedding(model_name=model_name)
        # Probe dimensionality once with a trivial input.
        self._dim = len(next(iter(self._model.embed(["_"]))))

    @property
    def dim(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [list(map(float, vec)) for vec in self._model.embed(texts)]


__all__ = ["Embedder", "HashingEmbedder", "FastEmbedEmbedder"]
