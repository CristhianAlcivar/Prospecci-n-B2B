"""ConversationMemoryAgent — keeps a per-lead interaction history and a
running summary (objective #11). Summary is heuristic by default; an LLM
can be plugged in to produce richer summaries."""
from __future__ import annotations

from ...domain.entities.conversation import Conversation
from ...domain.repositories.conversation_repository import ConversationRepository
from ...domain.value_objects.enums import MessageDirection
from ..ports.llm import LLMPort, is_simulated_text


class ConversationMemoryAgent:
    def __init__(
        self,
        conversations: ConversationRepository,
        llm: LLMPort | None = None,
    ) -> None:
        self._conversations = conversations
        self._llm = llm

    def record(
        self,
        lead_id: str,
        workspace_id: str,
        direction: MessageDirection,
        content: str,
        author: str = "system",
        draft_id: str | None = None,
    ) -> Conversation:
        conversation = self._conversations.get_or_create_for_lead(lead_id, workspace_id)
        conversation.add_message(direction, content, author=author, draft_id=draft_id)
        conversation.summary = self._summarize(conversation)
        return self._conversations.save(conversation)

    def _summarize(self, conversation: Conversation) -> str:
        recent = conversation.messages[-5:]
        bullets = [f"{m.author}: {m.content[:90]}" for m in recent]
        joined = " | ".join(bullets)
        if self._llm is not None and joined:
            try:
                summary = self._llm.complete(
                    f"Resume en una frase el estado de esta conversación:\n{joined}",
                    system="Eres un asistente que resume hilos de ventas.",
                    max_tokens=80,
                ).strip()
                if summary and not is_simulated_text(summary):
                    return summary
            except Exception:  # pragma: no cover - summary is best-effort
                pass
        return joined
