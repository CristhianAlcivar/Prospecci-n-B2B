from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime

from ..entities.search_conversation import SearchConversation


@dataclass(frozen=True)
class SearchConversationSummary:
    """Listing row for the sidebar: identity + freshness, no messages."""

    id: str
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class SearchConversationRepository(ABC):
    @abstractmethod
    def get(self, conversation_id: str) -> SearchConversation | None:
        """Full thread with its messages in seq order."""
        ...

    @abstractmethod
    def list_by_workspace(
        self, workspace_id: str, *, limit: int = 50
    ) -> list[SearchConversationSummary]:
        """Most recently active first."""
        ...

    @abstractmethod
    def save(self, conversation: SearchConversation) -> SearchConversation: ...
