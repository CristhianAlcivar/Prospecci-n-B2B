from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.enums import DraftChannel, DraftStatus
from ..value_objects.identifiers import new_id


@dataclass
class MessageDraft:
    """An outreach message SUGGESTED by the agent.

    Human-in-the-loop is enforced by the status machine: a draft must be
    explicitly approved before it can be marked as sent. The agent never
    sends on its own.
    """

    lead_id: str
    channel: DraftChannel
    content: str
    # Denormalized from the parent lead so ownership can be checked without
    # an extra join (tenant isolation on by-id access).
    workspace_id: str = ""
    rationale: str = ""
    created_by: str = "OutreachAgent"
    variant: str | None = None
    status: DraftStatus = DraftStatus.SUGGESTED
    conversation_id: str | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
    approved_at: datetime | None = None
    sent_at: datetime | None = None

    def approve(self) -> None:
        if self.status not in (DraftStatus.SUGGESTED, DraftStatus.REJECTED):
            raise ValueError(f"Cannot approve a draft in status {self.status}")
        self.status = DraftStatus.APPROVED
        self.approved_at = utcnow()
        self.updated_at = self.approved_at

    def reject(self) -> None:
        self.status = DraftStatus.REJECTED
        self.updated_at = utcnow()

    def mark_sent(self) -> None:
        # A draft can only be sent after a human approved it.
        if self.status != DraftStatus.APPROVED:
            raise ValueError("Draft must be approved by a human before sending")
        self.status = DraftStatus.SENT
        self.sent_at = utcnow()
        self.updated_at = self.sent_at
