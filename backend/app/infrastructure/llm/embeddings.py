"""Embedding adapters. The fake one is a deterministic hashing vectorizer:
shared tokens -> similar vectors, good enough for offline RAG demos."""
from __future__ import annotations

import hashlib
import math

from ...application.ports.embeddings import EmbeddingPort
from ...domain.services.text import tokenize


class FakeEmbedding(EmbeddingPort):
    def __init__(self, dim: int = 384) -> None:
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def simulated(self) -> bool:
        return True

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def _vector(self, text: str) -> list[float]:
        vec = [0.0] * self._dim
        for token in tokenize(text):
            h = int(hashlib.md5(token.encode("utf-8")).hexdigest(), 16)
            idx = h % self._dim
            sign = 1.0 if (h >> 8) & 1 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        return [x / norm for x in vec]


class OpenAIEmbedding(EmbeddingPort):
    def __init__(self, api_key: str, model: str = "text-embedding-3-small", dim: int = 1536) -> None:
        try:
            from openai import OpenAI
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise RuntimeError("openai not installed.") from exc
        from .openai_llm import openai_base_url

        self._client = OpenAI(api_key=api_key, base_url=openai_base_url())
        self._model = model
        self._dim = dim

    @property
    def dimension(self) -> int:
        return self._dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        # Pin the output size to the configured dimension so it matches the
        # vector store (text-embedding-3-* support shortening via `dimensions`;
        # without this the model returns its native 1536 and breaks the store).
        resp = self._client.embeddings.create(
            model=self._model, input=texts, dimensions=self._dim
        )
        return [d.embedding for d in resp.data]
