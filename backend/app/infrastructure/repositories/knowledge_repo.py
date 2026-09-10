from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.knowledge_document import KnowledgeDocument
from ...domain.repositories.knowledge_repository import KnowledgeRepository
from ..database.models import KnowledgeDocumentModel
from .mappers import knowledge_to_entity, knowledge_to_model


class SqlKnowledgeRepository(KnowledgeRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, document: KnowledgeDocument) -> KnowledgeDocument:
        with self._sf() as s:
            s.add(knowledge_to_model(document))
            s.commit()
        return document

    def get(self, document_id: str) -> KnowledgeDocument | None:
        with self._sf() as s:
            row = s.get(KnowledgeDocumentModel, document_id)
            return knowledge_to_entity(row) if row else None

    def list(self, workspace_id: str) -> list[KnowledgeDocument]:
        with self._sf() as s:
            stmt = (
                select(KnowledgeDocumentModel)
                .where(KnowledgeDocumentModel.workspace_id == workspace_id)
                .order_by(KnowledgeDocumentModel.created_at.desc())
            )
            return [knowledge_to_entity(r) for r in s.scalars(stmt).all()]

    def delete(self, document_id: str) -> None:
        with self._sf() as s:
            row = s.get(KnowledgeDocumentModel, document_id)
            if row is not None:
                s.delete(row)
                s.commit()
