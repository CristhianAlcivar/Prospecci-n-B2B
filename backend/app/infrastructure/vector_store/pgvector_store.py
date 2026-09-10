"""pgvector-backed vector store for PostgreSQL. Manages its own table
and the `vector` extension so it stays independent of Alembic."""
from __future__ import annotations

import logging
import re

from sqlalchemy import Column, MetaData, String, Table, Text, select, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Engine

from ...application.dto.external import VectorMatch, VectorRecord
from ...application.ports.vector_store import VectorStorePort

logger = logging.getLogger("prospeccion.vector_store")

_TABLE = "knowledge_vectors"
# format_type() renders the column as e.g. "vector(384)".
_DIM_RE = re.compile(r"\((\d+)\)")


class VectorDimensionMismatch(RuntimeError):
    """The stored index was built with a different embedding dimension.

    Raised at construction rather than left to blow up per query. The column
    is `vector(N)`: once EMBEDDING_DIM changes, every insert AND every search
    fails inside the adapter — and the callers treat retrieval as best-effort,
    so the errors get swallowed and RAG just quietly returns nothing. Failing
    at boot is what makes the cause visible.
    """

    def __init__(self, existing: int, configured: int) -> None:
        super().__init__(
            f"'{_TABLE}' está indexada con vectores de {existing} dimensiones "
            f"pero EMBEDDING_DIM={configured}. Los vectores existentes no se "
            f"pueden reutilizar: hay que reindexar. Pon "
            f"VECTOR_STORE_RECREATE_ON_DIM_CHANGE=true para que la tabla se "
            f"recree al arrancar y luego reindexa la base de conocimiento "
            f"(POST /knowledge/reindex)."
        )
        self.existing = existing
        self.configured = configured


class PgVectorStore(VectorStorePort):
    def __init__(self, engine: Engine, dim: int, *, recreate_on_dim_change: bool = False) -> None:
        from pgvector.sqlalchemy import Vector  # local import: PG-only path

        self._engine = engine
        self._dim = dim
        self._meta = MetaData()
        self._table = Table(
            _TABLE,
            self._meta,
            Column("id", String(40), primary_key=True),
            Column("workspace_id", String(32), index=True),
            Column("content", Text),
            Column("doc_metadata", JSONB),
            Column("embedding", Vector(dim)),
        )
        self._init_schema(recreate_on_dim_change)

    def _init_schema(self, recreate_on_dim_change: bool) -> None:
        with self._engine.begin() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            existing = self._existing_dim(conn)
            if existing is not None and existing != self._dim:
                if not recreate_on_dim_change:
                    raise VectorDimensionMismatch(existing, self._dim)
                # Destructive, so it happens only behind the explicit flag and
                # it says so: the document TEXT survives in `knowledge_documents`,
                # which is what makes the reindex able to rebuild these rows.
                logger.warning(
                    "Recreando '%s': la tabla tenía vectores de %d dimensiones y "
                    "EMBEDDING_DIM=%d. Se descartan los vectores indexados; "
                    "reindexa la base de conocimiento (POST /knowledge/reindex) "
                    "o la búsqueda semántica quedará vacía.",
                    _TABLE,
                    existing,
                    self._dim,
                )
                conn.execute(text(f"DROP TABLE IF EXISTS {_TABLE}"))
            self._meta.create_all(conn, tables=[self._table])

    def _existing_dim(self, conn) -> int | None:
        """Dimension the `embedding` column was actually created with.

        None when the table does not exist yet (to_regclass yields NULL, which
        matches no row) — the normal first-boot path.
        """
        rendered = conn.execute(
            text(
                "SELECT format_type(a.atttypid, a.atttypmod) "
                "FROM pg_attribute a "
                "WHERE a.attrelid = to_regclass(:table) "
                "AND a.attname = 'embedding' AND NOT a.attisdropped"
            ),
            {"table": _TABLE},
        ).scalar()
        if not rendered:
            return None
        match = _DIM_RE.search(str(rendered))
        return int(match.group(1)) if match else None

    def upsert(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        with self._engine.begin() as conn:
            for r in records:
                conn.execute(
                    self._table.insert().values(
                        id=r.id,
                        workspace_id=r.workspace_id,
                        content=r.content,
                        doc_metadata=r.metadata,
                        embedding=r.embedding,
                    )
                )

    def query(
        self,
        embedding: list[float],
        top_k: int = 5,
        *,
        workspace_id: str | None = None,
        filters: dict | None = None,
    ) -> list[VectorMatch]:
        distance = self._table.c.embedding.cosine_distance(embedding).label("distance")
        stmt = select(
            self._table.c.id,
            self._table.c.content,
            self._table.c.doc_metadata,
            distance,
        )
        if workspace_id:
            stmt = stmt.where(self._table.c.workspace_id == workspace_id)
        if filters:
            for key, value in filters.items():
                stmt = stmt.where(self._table.c.doc_metadata[key].astext == str(value))
        stmt = stmt.order_by(distance).limit(top_k)

        with self._engine.connect() as conn:
            rows = conn.execute(stmt).all()
        return [
            VectorMatch(
                id=row.id,
                content=row.content,
                score=1.0 - float(row.distance),
                metadata=row.doc_metadata or {},
            )
            for row in rows
        ]

    def delete(self, *, document_id: str | None = None, workspace_id: str | None = None) -> None:
        stmt = self._table.delete()
        if document_id:
            stmt = stmt.where(self._table.c.doc_metadata["document_id"].astext == document_id)
        elif workspace_id:
            stmt = stmt.where(self._table.c.workspace_id == workspace_id)
        else:
            return
        with self._engine.begin() as conn:
            conn.execute(stmt)
