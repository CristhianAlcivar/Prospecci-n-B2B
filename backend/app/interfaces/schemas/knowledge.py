from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from ...application.dto.commands import KnowledgeSearchResult
from ...application.use_cases.knowledge import ReindexSummary
from ...domain.entities.knowledge_document import KnowledgeDocument


class KnowledgeUploadRequest(BaseModel):
    title: str
    content: str
    doc_type: str = "other"
    source: str | None = None


class KnowledgeOut(BaseModel):
    id: str
    title: str
    doc_type: str
    source: str | None
    chunk_count: int
    content_preview: str
    created_at: datetime

    @classmethod
    def from_entity(cls, d: KnowledgeDocument) -> "KnowledgeOut":
        return cls(
            id=d.id,
            title=d.title,
            doc_type=d.doc_type.value,
            source=d.source,
            chunk_count=d.chunk_count,
            content_preview=(d.content or "")[:240],
            created_at=d.created_at,
        )


class KnowledgeDetailOut(KnowledgeOut):
    """One document with its full text.

    The list endpoint returns only a 240-char preview because it ships every
    document of the workspace at once; the detail view is what the reader
    opens to check what an agent actually retrieves, so it carries the body.
    """

    content: str

    @classmethod
    def from_entity(cls, d: KnowledgeDocument) -> "KnowledgeDetailOut":
        base = KnowledgeOut.from_entity(d)
        return cls(**base.model_dump(), content=d.content or "")


class KnowledgeSearchRequest(BaseModel):
    query: str
    top_k: int = 5


class ReindexResultOut(BaseModel):
    documents: int
    chunks: int
    failed: int

    @classmethod
    def from_summary(cls, s: ReindexSummary) -> "ReindexResultOut":
        return cls(documents=s.documents, chunks=s.chunks, failed=s.failed)


class KnowledgeHitOut(BaseModel):
    content: str
    score: float
    document_id: str | None
    title: str | None
    doc_type: str | None


class KnowledgeSearchResultOut(BaseModel):
    query: str
    hits: list[KnowledgeHitOut]

    @classmethod
    def from_result(cls, res: KnowledgeSearchResult) -> "KnowledgeSearchResultOut":
        return cls(
            query=res.query,
            hits=[
                KnowledgeHitOut(
                    content=h.content,
                    score=h.score,
                    document_id=h.document_id,
                    title=h.title,
                    doc_type=h.doc_type,
                )
                for h in res.hits
            ],
        )
