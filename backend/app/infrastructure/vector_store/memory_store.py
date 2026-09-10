"""In-memory vector store (numpy cosine). Used for local/SQLite runs.
Process-local; the app seeds knowledge at startup so search works."""
from __future__ import annotations

import numpy as np

from ...application.dto.external import VectorMatch, VectorRecord
from ...application.ports.vector_store import VectorStorePort


class InMemoryVectorStore(VectorStorePort):
    def __init__(self) -> None:
        self._records: dict[str, dict] = {}

    def upsert(self, records: list[VectorRecord]) -> None:
        for r in records:
            self._records[r.id] = {
                "embedding": np.asarray(r.embedding, dtype=float),
                "content": r.content,
                "workspace_id": r.workspace_id,
                "metadata": r.metadata,
            }

    def query(
        self,
        embedding: list[float],
        top_k: int = 5,
        *,
        workspace_id: str | None = None,
        filters: dict | None = None,
    ) -> list[VectorMatch]:
        q = np.asarray(embedding, dtype=float)
        q_norm = float(np.linalg.norm(q)) or 1.0
        matches: list[VectorMatch] = []
        for rid, rec in self._records.items():
            if workspace_id and rec["workspace_id"] != workspace_id:
                continue
            if filters and not all(rec["metadata"].get(k) == v for k, v in filters.items()):
                continue
            e = rec["embedding"]
            denom = (float(np.linalg.norm(e)) or 1.0) * q_norm
            score = float(np.dot(q, e) / denom)
            matches.append(
                VectorMatch(id=rid, content=rec["content"], score=score, metadata=rec["metadata"])
            )
        matches.sort(key=lambda m: m.score, reverse=True)
        return matches[:top_k]

    def delete(self, *, document_id: str | None = None, workspace_id: str | None = None) -> None:
        to_delete = [
            rid
            for rid, rec in self._records.items()
            if (document_id and rec["metadata"].get("document_id") == document_id)
            or (workspace_id and rec["workspace_id"] == workspace_id)
        ]
        for rid in to_delete:
            self._records.pop(rid, None)
