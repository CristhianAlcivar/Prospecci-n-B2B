from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.enums import DraftChannel, MessageDirection
from ..value_objects.identifiers import new_id


@dataclass
class ConversationMessage:
    """A single entry in the interaction history of a lead."""

    conversation_id: str
    direction: MessageDirection
    content: str
    author: str = "system"
    draft_id: str | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class Conversation:
    """Interaction thread with a lead. Holds the running memory summary."""

    lead_id: str
    workspace_id: str
    channel: DraftChannel = DraftChannel.LINKEDIN
    summary: str = ""
    status: str = "open"
    messages: list[ConversationMessage] = field(default_factory=list)
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
    last_interaction_at: datetime | None = None

    def add_message(
        self,
        direction: MessageDirection,
        content: str,
        author: str = "system",
        draft_id: str | None = None,
    ) -> ConversationMessage:
        msg = ConversationMessage(
            conversation_id=self.id,
            direction=direction,
            content=content,
            author=author,
            draft_id=draft_id,
        )
        self.messages.append(msg)
        self.last_interaction_at = msg.created_at
        self.updated_at = msg.created_at
        return msg

    @property
    def message_count(self) -> int:
        return len(self.messages)
