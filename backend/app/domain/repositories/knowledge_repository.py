from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.knowledge_document import KnowledgeDocument


class KnowledgeRepository(ABC):
    @abstractmethod
    def add(self, document: KnowledgeDocument) -> KnowledgeDocument: ...

    @abstractmethod
    def get(self, document_id: str) -> KnowledgeDocument | None: ...

    @abstractmethod
    def list(self, workspace_id: str) -> list[KnowledgeDocument]: ...

    @abstractmethod
    def delete(self, document_id: str) -> None: ...
