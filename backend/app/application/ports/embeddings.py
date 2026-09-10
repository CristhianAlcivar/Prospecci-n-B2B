from __future__ import annotations

from abc import ABC, abstractmethod


class EmbeddingPort(ABC):
    """Turn text into vectors for semantic search (RAG)."""

    @property
    @abstractmethod
    def dimension(self) -> int: ...

    @property
    def simulated(self) -> bool:
        """True when the vectors carry no semantics (hashing stand-in).

        Callers that FEED A PROMPT must check this. A hashing vectorizer does
        not merely rank worse — measured on this repo's own seed documents it
        ranks an HR vacation policy above the retail playbook for a retail
        query, and scores an unrelated query in the same band as a relevant
        one. There is no threshold that separates those, so retrieved text is
        not evidence and must not be presented to a model as such.
        """
        return False

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]: ...

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]
