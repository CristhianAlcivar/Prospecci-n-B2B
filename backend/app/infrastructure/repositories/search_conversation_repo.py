from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.search_conversation import SearchConversation
from ...domain.repositories.search_conversation_repository import (
    SearchConversationRepository,
    SearchConversationSummary,
)
from ..database.models import SearchChatMessageModel, SearchConversationModel
from .mappers import search_conversation_to_entity


class SqlSearchConversationRepository(SearchConversationRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get(self, conversation_id: str) -> SearchConversation | None:
        with self._sf() as s:
            row = s.get(SearchConversationModel, conversation_id)
            if row is None:
                return None
            msgs = list(
                s.scalars(
                    select(SearchChatMessageModel)
                    .where(SearchChatMessageModel.conversation_id == row.id)
                    .order_by(SearchChatMessageModel.seq.asc())
                ).all()
            )
            return search_conversation_to_entity(row, msgs)

    def list_by_workspace(
        self, workspace_id: str, *, limit: int = 50
    ) -> list[SearchConversationSummary]:
        with self._sf() as s:
            counts = (
                select(
                    SearchChatMessageModel.conversation_id.label("cid"),
                    func.count().label("n"),
                )
                .group_by(SearchChatMessageModel.conversation_id)
                .subquery()
            )
            rows = s.execute(
                select(SearchConversationModel, func.coalesce(counts.c.n, 0))
                .outerjoin(counts, counts.c.cid == SearchConversationModel.id)
                .where(SearchConversationModel.workspace_id == workspace_id)
                .order_by(SearchConversationModel.updated_at.desc())
                .limit(limit)
            ).all()
            return [
                SearchConversationSummary(
                    id=row.id,
                    title=row.title,
                    message_count=int(n),
                    created_at=row.created_at,
                    updated_at=row.updated_at,
                )
                for row, n in rows
            ]

    def save(self, conversation: SearchConversation) -> SearchConversation:
        with self._sf() as s:
            row = s.get(SearchConversationModel, conversation.id)
            if row is None:
                s.add(
                    SearchConversationModel(
                        id=conversation.id,
                        workspace_id=conversation.workspace_id,
                        created_by=conversation.created_by,
                        title=conversation.title,
                        created_at=conversation.created_at,
                        updated_at=conversation.updated_at,
                    )
                )
            else:
                row.title = conversation.title
                row.updated_at = conversation.updated_at
            # Without relationship() mappings (this codebase maps FKs as plain
            # columns) the unit of work does NOT order these two inserts by
            # dependency — flush the parent row first or SQLite's FK pragma
            # rejects the messages of a brand-new conversation.
            s.flush()

            # Messages are immutable once written: only append the new ones.
            existing_ids = set(
                s.scalars(
                    select(SearchChatMessageModel.id).where(
                        SearchChatMessageModel.conversation_id == conversation.id
                    )
                ).all()
            )
            for msg in conversation.messages:
                if msg.id not in existing_ids:
                    s.add(
                        SearchChatMessageModel(
                            id=msg.id,
                            conversation_id=conversation.id,
                            seq=msg.seq,
                            role=msg.role,
                            content=msg.content,
                            payload=msg.payload,
                            created_at=msg.created_at,
                        )
                    )
            s.commit()
        return conversation
