from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel

from ...domain.entities.message_draft import MessageDraft


class GenerateDraftRequest(BaseModel):
    channel: str = "linkedin"
    instructions: str | None = None


class DraftOut(BaseModel):
    id: str
    lead_id: str
    channel: str
    status: str
    content: str
    rationale: str
    created_by: str
    created_at: datetime
    updated_at: datetime
    approved_at: datetime | None
    sent_at: datetime | None

    @classmethod
    def from_entity(cls, d: MessageDraft) -> "DraftOut":
        return cls(
            id=d.id,
            lead_id=d.lead_id,
            channel=d.channel.value,
            status=d.status.value,
            content=d.content,
            rationale=d.rationale,
            created_by=d.created_by,
            created_at=d.created_at,
            updated_at=d.updated_at,
            approved_at=d.approved_at,
            sent_at=d.sent_at,
        )
