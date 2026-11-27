"""Multi-turn conversational company search.

Wraps the orchestrator–worker search with the persistent thread: loads the
conversation, hands its recent history to the orchestrator (so follow-ups
inherit the previous filters), and stores both turns — the user's message and
the assistant's answer with its structured trace — under consecutive sequence
numbers.
"""
from __future__ import annotations

import inspect
from dataclasses import dataclass

from .. import progress
from ..agents.search_orchestrator import (
    OrchestratedSearch,
    SearchOrchestrator,
    build_payload,
)
from ..discovery.patch import StatePatch, describe_patch, parse_patch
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
        context: object = None,
        patch: object = None,
        limit: int | None = None,
    ) -> ConversationalSearchOutcome:
        text = (message or "").strip()
        # A patch is the UI's deterministic path: it needs no message. A
        # message with a patch is ambiguous (which one wins?), so it is refused.
        parsed_patch: StatePatch | None = parse_patch(patch) if patch is not None else None
        if parsed_patch is not None and parsed_patch.empty:
            parsed_patch = None
        if parsed_patch is not None and text:
            raise ValidationError("Envía un mensaje o un patch, no ambos")
        if not text and parsed_patch is None:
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
        if parsed_patch is not None:
            # Readable content for the thread ("Quitar filtro: ventas mínimas").
            text = describe_patch(parsed_patch)
            search = self._orchestrator.run_patch(
                parsed_patch, history, context=context, limit=limit, label=text
            )
        else:
            search = self._orchestrator.run(
                text,
                history,
                **_context_kwargs(
                    self._orchestrator.run,
                    workspace_id=workspace_id,
                    user_id=user_id,
                    context=context,
                    limit=limit,
                ),
            )
        if not conversation.title:
            conversation.title = (search.title or text)[:120]
        user_message = conversation.add_message("user", text)
        payload = build_payload(search)
        # What each agent did and consulted, kept with the turn so a reopened
        # thread can still show how the answer was reached.
        trace = progress.current()
        if trace:
            payload["trace"] = trace
        assistant_message = conversation.add_message(
            "assistant", search.answer, payload=payload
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


def _context_kwargs(run, **context) -> dict:
    """The caller identity the orchestrator's ``run`` accepts, by keyword.

    The orchestrator needs the workspace to investigate (it promotes the
    company into an account of THAT workspace), but ``run(message, history)``
    is a long-standing contract with stand-ins in tests and elsewhere: only
    pass the keywords the target actually declares, so older callables keep
    working untouched."""
    try:
        params = inspect.signature(run).parameters
    except (TypeError, ValueError):
        return {}
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(context)
    return {k: v for k, v in context.items() if k in params}
