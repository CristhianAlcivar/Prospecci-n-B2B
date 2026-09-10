from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.conversation import Conversation


class ConversationRepository(ABC):
    @abstractmethod
    def get_or_create_for_lead(self, lead_id: str, workspace_id: str) -> Conversation: ...

    @abstractmethod
    def get(self, conversation_id: str) -> Conversation | None: ...

    @abstractmethod
    def list_by_lead(self, lead_id: str) -> list[Conversation]: ...

    @abstractmethod
    def save(self, conversation: Conversation) -> Conversation:
        """Persist the conversation and its messages (upsert)."""
