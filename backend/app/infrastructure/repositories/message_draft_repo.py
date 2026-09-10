from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ...domain.entities.message_draft import MessageDraft
from ...domain.repositories.message_draft_repository import MessageDraftRepository
from ..database.models import LeadModel, MessageDraftModel
from .mappers import draft_to_entity, draft_to_model


class SqlMessageDraftRepository(MessageDraftRepository):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._sf = session_factory

    def add(self, draft: MessageDraft) -> MessageDraft:
        with self._sf() as s:
            workspace_id = s.scalar(
                select(LeadModel.workspace_id).where(LeadModel.id == draft.lead_id)
            ) or ""
            s.add(draft_to_model(draft, workspace_id))
            s.commit()
        return draft

    def get(self, draft_id: str) -> MessageDraft | None:
        with self._sf() as s:
            row = s.get(MessageDraftModel, draft_id)
            return draft_to_entity(row) if row else None

    def list_by_lead(self, lead_id: str) -> list[MessageDraft]:
        with self._sf() as s:
            stmt = (
                select(MessageDraftModel)
                .where(MessageDraftModel.lead_id == lead_id)
                .order_by(MessageDraftModel.created_at.desc())
            )
            return [draft_to_entity(r) for r in s.scalars(stmt).all()]

    def list_by_workspace(self, workspace_id: str, status: str | None = None) -> list[MessageDraft]:
        with self._sf() as s:
            stmt = select(MessageDraftModel).where(
                MessageDraftModel.workspace_id == workspace_id
            )
            if status:
                stmt = stmt.where(MessageDraftModel.status == status)
            stmt = stmt.order_by(MessageDraftModel.created_at.desc())
            return [draft_to_entity(r) for r in s.scalars(stmt).all()]

    def update(self, draft: MessageDraft) -> MessageDraft:
        with self._sf() as s:
            row = s.get(MessageDraftModel, draft.id)
            if row is not None:
                row.status = draft.status.value
                row.content = draft.content
                row.rationale = draft.rationale
                row.updated_at = draft.updated_at
                row.approved_at = draft.approved_at
                row.sent_at = draft.sent_at
                s.commit()
        return draft
