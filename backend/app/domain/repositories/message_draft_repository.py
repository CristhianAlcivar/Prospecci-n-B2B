from __future__ import annotations

from abc import ABC, abstractmethod

from ..entities.message_draft import MessageDraft


class MessageDraftRepository(ABC):
    @abstractmethod
    def add(self, draft: MessageDraft) -> MessageDraft: ...

    @abstractmethod
    def get(self, draft_id: str) -> MessageDraft | None: ...

    @abstractmethod
    def list_by_lead(self, lead_id: str) -> list[MessageDraft]: ...

    @abstractmethod
    def list_by_workspace(self, workspace_id: str, status: str | None = None) -> list[MessageDraft]:
        """Drafts across the workspace (joined through their lead)."""

    @abstractmethod
    def update(self, draft: MessageDraft) -> MessageDraft: ...
