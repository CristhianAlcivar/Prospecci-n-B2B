from __future__ import annotations

import logging
from dataclasses import dataclass

from ...domain.entities.knowledge_document import KnowledgeDocument
from ...domain.repositories.knowledge_repository import KnowledgeRepository
from ...domain.services.text import chunk_text
from ...domain.value_objects.enums import KnowledgeType
from ..agents.knowledge_retrieval_agent import KnowledgeRetrievalAgent
from ..dto.commands import (
    KnowledgeSearchHit,
    KnowledgeSearchQuery,
    KnowledgeSearchResult,
)

logger = logging.getLogger("prospeccion.knowledge")


class UploadKnowledgeDocument:
    """Ingest a document into the RAG base: store text + index chunks."""

    def __init__(
        self,
        knowledge: KnowledgeRepository,
        retrieval: KnowledgeRetrievalAgent,
    ) -> None:
        self._knowledge = knowledge
        self._retrieval = retrieval

    def execute(
        self,
        workspace_id: str,
        title: str,
        content: str,
        doc_type: KnowledgeType = KnowledgeType.OTHER,
        source: str | None = None,
    ) -> KnowledgeDocument:
        document = KnowledgeDocument(
            workspace_id=workspace_id,
            title=title,
            content=content,
            doc_type=doc_type,
            source=source,
        )
        chunks = chunk_text(content)
        document.chunk_count = self._retrieval.index_document(document, chunks)
        return self._knowledge.add(document)


class SearchKnowledgeBase:
    """Objective — semantic search over the knowledge base (RAG)."""

    def __init__(self, retrieval: KnowledgeRetrievalAgent) -> None:
        self._retrieval = retrieval

    def execute(self, query: KnowledgeSearchQuery) -> KnowledgeSearchResult:
        matches = self._retrieval.retrieve(query.workspace_id, query.query, query.top_k)
        hits = [
            KnowledgeSearchHit(
                content=m.content,
                score=round(m.score, 4),
                document_id=m.metadata.get("document_id"),
                title=m.metadata.get("title"),
                doc_type=m.metadata.get("doc_type"),
            )
            for m in matches
        ]
        return KnowledgeSearchResult(query=query.query, hits=hits)


class ListKnowledge:
    def __init__(self, knowledge: KnowledgeRepository) -> None:
        self._knowledge = knowledge

    def execute(self, workspace_id: str) -> list[KnowledgeDocument]:
        return self._knowledge.list(workspace_id)


@dataclass
class ReindexSummary:
    documents: int = 0
    chunks: int = 0
    failed: int = 0


class ReindexKnowledgeBase:
    """Rebuild every vector of a workspace from the stored document text.

    Needed whenever the embedding model or dimension changes: vectors from two
    different models are not comparable, so the old ones cannot be kept. The
    source of truth is `knowledge_documents.content`, which is why this can be
    replayed at any time without re-uploading anything.

    Deletes first, then re-embeds. If a document fails mid-run its chunks stay
    missing rather than stale — a gap in retrieval is recoverable by running
    this again; a vector from the previous model silently ranking against the
    new ones is not.
    """

    def __init__(
        self,
        knowledge: KnowledgeRepository,
        retrieval: KnowledgeRetrievalAgent,
    ) -> None:
        self._knowledge = knowledge
        self._retrieval = retrieval

    def execute(self, workspace_id: str) -> ReindexSummary:
        documents = self._knowledge.list(workspace_id)
        self._retrieval.purge(workspace_id)
        summary = ReindexSummary()
        for document in documents:
            try:
                chunks = chunk_text(document.content)
                indexed = self._retrieval.index_document(document, chunks)
            except Exception:  # one bad document must not abort the rest
                logger.exception("reindex failed for document %s", document.id)
                summary.failed += 1
                continue
            summary.documents += 1
            summary.chunks += indexed
        # `chunk_count` on the entity is deliberately not rewritten: chunking is
        # deterministic over unchanged content, and the repository exposes no
        # update. The fresh counts travel in this summary instead.
        logger.info(
            "Reindexed workspace %s: %d documents, %d chunks, %d failed",
            workspace_id,
            summary.documents,
            summary.chunks,
            summary.failed,
        )
        return summary
