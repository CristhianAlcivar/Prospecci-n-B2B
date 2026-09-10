from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.conversation import Conversation
from ...domain.repositories.conversation_repository import ConversationRepository
from ..database.models import ConversationMessageModel, ConversationModel
from .mappers import conversation_to_entity


class SqlConversationRepository(ConversationRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def get_or_create_for_lead(self, lead_id: str, workspace_id: str) -> Conversation:
        with self._sf() as s:
            row = s.scalars(
                select(ConversationModel)
                .where(ConversationModel.lead_id == lead_id)
                .order_by(ConversationModel.created_at.desc())
            ).first()
            if row is not None:
                msgs = self._messages(s, row.id)
                return conversation_to_entity(row, msgs)

        conversation = Conversation(lead_id=lead_id, workspace_id=workspace_id)
        return self.save(conversation)

    def get(self, conversation_id: str) -> Conversation | None:
        with self._sf() as s:
            row = s.get(ConversationModel, conversation_id)
            if row is None:
                return None
            return conversation_to_entity(row, self._messages(s, row.id))

    def list_by_lead(self, lead_id: str) -> list[Conversation]:
        with self._sf() as s:
            rows = s.scalars(
                select(ConversationModel)
                .where(ConversationModel.lead_id == lead_id)
                .order_by(ConversationModel.created_at.desc())
            ).all()
            return [conversation_to_entity(r, self._messages(s, r.id)) for r in rows]

    def save(self, conversation: Conversation) -> Conversation:
        with self._sf() as s:
            row = s.get(ConversationModel, conversation.id)
            if row is None:
                row = ConversationModel(
                    id=conversation.id,
                    lead_id=conversation.lead_id,
                    workspace_id=conversation.workspace_id,
                    channel=conversation.channel.value,
                    summary=conversation.summary,
                    status=conversation.status,
                    created_at=conversation.created_at,
                    updated_at=conversation.updated_at,
                    last_interaction_at=conversation.last_interaction_at,
                )
                s.add(row)
            else:
                row.summary = conversation.summary
                row.status = conversation.status
                row.channel = conversation.channel.value
                row.updated_at = conversation.updated_at
                row.last_interaction_at = conversation.last_interaction_at

            existing_ids = set(
                s.scalars(
                    select(ConversationMessageModel.id).where(
                        ConversationMessageModel.conversation_id == conversation.id
                    )
                ).all()
            )
            for msg in conversation.messages:
                if msg.id not in existing_ids:
                    s.add(
                        ConversationMessageModel(
                            id=msg.id,
                            conversation_id=conversation.id,
                            direction=msg.direction.value,
                            content=msg.content,
                            author=msg.author,
                            draft_id=msg.draft_id,
                            created_at=msg.created_at,
                        )
                    )
            s.commit()
        return conversation

    @staticmethod
    def _messages(s: Session, conversation_id: str) -> list[ConversationMessageModel]:
        return list(
            s.scalars(
                select(ConversationMessageModel)
                .where(ConversationMessageModel.conversation_id == conversation_id)
                .order_by(ConversationMessageModel.created_at.asc())
            ).all()
        )
