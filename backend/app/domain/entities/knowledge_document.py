from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.enums import KnowledgeType
from ..value_objects.identifiers import new_id


@dataclass
class KnowledgeDocument:
    """A document in the RAG knowledge base (playbook, company info, etc.).

    The text lives here; its embedded chunks live in the vector store,
    keyed by ``document_id`` in their metadata.
    """

    workspace_id: str
    title: str
    content: str
    doc_type: KnowledgeType = KnowledgeType.OTHER
    source: str | None = None
    chunk_count: int = 0
    metadata: dict = field(default_factory=dict)
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
