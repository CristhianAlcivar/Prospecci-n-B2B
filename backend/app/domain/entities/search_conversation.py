"""Persistent thread of the conversational company search.

Unlike ``Conversation`` (the outreach thread with a LEAD), this is the chat
the USER has with the search assistant. Every question and every answer is
stored with an explicit, gap-free sequence number (``seq`` = 1, 2, 3…) so the
thread replays in exact dialogue order and follow-up messages ("de esas, solo
las de Guayas") can be interpreted against the real history.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.identifiers import new_id


@dataclass
class SearchChatMessage:
    """One turn of the thread, ordered by ``seq`` inside its conversation."""

    conversation_id: str
    seq: int
    role: str  # "user" | "assistant"
    content: str
    # Structured record of what the assistant did on this turn (tasks planned
    # by the orchestrator, applied filters, totals, result rows) so the UI can
    # re-render the whole thread without re-running any search. None for user
    # messages.
    payload: dict | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)


@dataclass
class SearchConversation:
    """A search thread scoped to a workspace (and the user who started it)."""

    workspace_id: str
    created_by: str | None = None
    title: str = ""
    messages: list[SearchChatMessage] = field(default_factory=list)
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)

    def add_message(
        self, role: str, content: str, payload: dict | None = None
    ) -> SearchChatMessage:
        msg = SearchChatMessage(
            conversation_id=self.id,
            seq=self.next_seq,
            role=role,
            content=content,
            payload=payload,
        )
        self.messages.append(msg)
        self.updated_at = msg.created_at
        return msg

    @property
    def next_seq(self) -> int:
        # Messages are kept in seq order (the repository loads them that way),
        # so the last one always carries the highest number.
        return (self.messages[-1].seq + 1) if self.messages else 1

    @property
    def message_count(self) -> int:
        return len(self.messages)
