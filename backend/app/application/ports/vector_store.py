from __future__ import annotations

from abc import ABC, abstractmethod

from ..dto.external import VectorMatch, VectorRecord


class VectorStorePort(ABC):
    """Vector index for RAG. pgvector in Postgres; in-memory for SQLite."""

    @abstractmethod
    def upsert(self, records: list[VectorRecord]) -> None: ...

    @abstractmethod
    def query(
        self,
        embedding: list[float],
        top_k: int = 5,
        *,
        workspace_id: str | None = None,
        filters: dict | None = None,
    ) -> list[VectorMatch]: ...

    @abstractmethod
    def delete(self, *, document_id: str | None = None, workspace_id: str | None = None) -> None: ...
