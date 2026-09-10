"""Multi-turn conversational company search.

Wraps the orchestrator–worker search with the persistent thread: loads the
conversation, hands its recent history to the orchestrator (so follow-ups
inherit the previous filters), and stores both turns — the user's message and
the assistant's answer with its structured trace — under consecutive sequence
numbers.
"""
from __future__ import annotations

from dataclasses import dataclass

from ..agents.search_orchestrator import (
    OrchestratedSearch,
    SearchOrchestrator,
    build_payload,
)
from ..errors import NotFoundError, ValidationError
from ...domain.entities.search_conversation import (
    SearchChatMessage,
    SearchConversation,
)
from ...domain.repositories.search_conversation_repository import (
    SearchConversationRepository,
    SearchConversationSummary,
)


@dataclass
class ConversationalSearchOutcome:
    conversation: SearchConversation
    user_message: SearchChatMessage
    assistant_message: SearchChatMessage
    search: OrchestratedSearch


class ConversationalCompanySearch:
    def __init__(
        self,
        orchestrator: SearchOrchestrator,
        conversations: SearchConversationRepository,
        *,
        history_limit: int = 8,
    ) -> None:
        self._orchestrator = orchestrator
        self._conversations = conversations
        self._history_limit = history_limit

    def execute(
        self,
        *,
        workspace_id: str,
        message: str,
        conversation_id: str | None = None,
        user_id: str | None = None,
    ) -> ConversationalSearchOutcome:
        text = (message or "").strip()
        if not text:
            raise ValidationError("El mensaje no puede estar vacío")
        conversation: SearchConversation | None = None
        if conversation_id:
            conversation = self._conversations.get(conversation_id)
            # A thread from another workspace must look nonexistent, not
            # forbidden — 404 leaks nothing about foreign conversations.
            if conversation is None or conversation.workspace_id != workspace_id:
                raise NotFoundError("Conversación no encontrada")
        if conversation is None:
            conversation = SearchConversation(
                workspace_id=workspace_id, created_by=user_id
            )
        history = list(conversation.messages)[-self._history_limit :]
        search = self._orchestrator.run(text, history)
        if not conversation.title:
            conversation.title = (search.title or text)[:120]
        user_message = conversation.add_message("user", text)
        assistant_message = conversation.add_message(
            "assistant", search.answer, payload=build_payload(search)
        )
        self._conversations.save(conversation)
        return ConversationalSearchOutcome(
            conversation=conversation,
            user_message=user_message,
            assistant_message=assistant_message,
            search=search,
        )

    def get_conversation(
        self, workspace_id: str, conversation_id: str
    ) -> SearchConversation:
        conversation = self._conversations.get(conversation_id)
        if conversation is None or conversation.workspace_id != workspace_id:
            raise NotFoundError("Conversación no encontrada")
        return conversation

    def list_conversations(
        self, workspace_id: str, *, limit: int = 50
    ) -> list[SearchConversationSummary]:
        return self._conversations.list_by_workspace(workspace_id, limit=limit)
