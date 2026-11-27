from __future__ import annotations

from ...application.dto.commands import KnowledgeSearchQuery
from ...application.errors import NotFoundError
from ...container import Container
from ...domain.value_objects.enums import KnowledgeType
from ..schemas.knowledge import (
    KnowledgeDetailOut,
    KnowledgeOut,
    KnowledgeSearchRequest,
    KnowledgeSearchResultOut,
    KnowledgeUploadRequest,
    ReindexResultOut,
)


class KnowledgeController:
    def __init__(self, container: Container, workspace_id: str) -> None:
        self._c = container
        self._ws = workspace_id

    def list(self) -> list[KnowledgeOut]:
        return [KnowledgeOut.from_entity(d) for d in self._c.list_knowledge_uc.execute(self._ws)]

    def get(self, document_id: str) -> KnowledgeDetailOut:
        document = self._c.knowledge_repo.get(document_id)
        # Hide documents from other workspaces behind a 404.
        if document is None or document.workspace_id != self._ws:
            raise NotFoundError(f"Knowledge document {document_id} not found")
        return KnowledgeDetailOut.from_entity(document)

    def upload(self, body: KnowledgeUploadRequest) -> KnowledgeOut:
        doc = self._c.upload_knowledge_uc.execute(
            workspace_id=self._ws,
            title=body.title,
            content=body.content,
            doc_type=KnowledgeType(body.doc_type),
            source=body.source,
        )
        return KnowledgeOut.from_entity(doc)

    def search(self, body: KnowledgeSearchRequest) -> KnowledgeSearchResultOut:
        result = self._c.search_knowledge_uc.execute(
            KnowledgeSearchQuery(workspace_id=self._ws, query=body.query, top_k=body.top_k)
        )
        return KnowledgeSearchResultOut.from_result(result)

    def reindex(self) -> ReindexResultOut:
        return ReindexResultOut.from_summary(
            self._c.reindex_knowledge_uc.execute(self._ws)
        )
