"""Unit tests for the multi-turn conversational search use case."""
from __future__ import annotations

import pytest

from app.application.agents.search_orchestrator import (
    OrchestratedSearch,
    TaskOutcome,
)
from app.application.errors import NotFoundError, ValidationError
from app.application.use_cases.conversational_search import (
    ConversationalCompanySearch,
)
from app.domain.entities.search_conversation import SearchConversation
from app.domain.repositories.ec_company_repository import EcCompanyFilter


class _FakeConversationRepo:
    def __init__(self) -> None:
        self.saved: dict[str, SearchConversation] = {}

    def get(self, conversation_id):
        return self.saved.get(conversation_id)

    def list_by_workspace(self, workspace_id, *, limit=50):
        return [
            c for c in self.saved.values() if c.workspace_id == workspace_id
        ][:limit]

    def save(self, conversation):
        self.saved[conversation.id] = conversation
        return conversation


class _StubOrchestrator:
    """Records (message, history) per call and returns a canned search."""

    def __init__(self, title="Hilo de prueba") -> None:
        self.calls: list[tuple[str, list]] = []
        self._title = title

    def run(self, message, history=()):
        self.calls.append((message, list(history)))
        outcome = TaskOutcome(
            label="tarea",
            filter=EcCompanyFilter(q=message),
            lookup=False,
            results=[],
            total=7,
        )
        return OrchestratedSearch(
            answer=f"respuesta a: {message}",
            intent="intención",
            title=self._title,
            tasks=[outcome],
        )


def _uc(repo=None, orch=None):
    repo = repo if repo is not None else _FakeConversationRepo()
    orch = orch if orch is not None else _StubOrchestrator()
    return ConversationalCompanySearch(orch, repo), repo, orch


def test_first_turn_creates_thread_with_seq_1_and_2():
    uc, repo, orch = _uc()

    out = uc.execute(workspace_id="ws1", message="call centers", user_id="u1")

    conv = repo.saved[out.conversation.id]
    assert conv.workspace_id == "ws1"
    assert conv.created_by == "u1"
    assert conv.title == "Hilo de prueba"  # planner title wins
    assert [(m.seq, m.role) for m in conv.messages] == [(1, "user"), (2, "assistant")]
    assert out.user_message.content == "call centers"
    assert out.assistant_message.content == "respuesta a: call centers"
    # The assistant turn stores its structured trace for later replay.
    assert out.assistant_message.payload["tasks"][0]["total"] == 7
    # First turn: the orchestrator saw no history.
    assert orch.calls[0][1] == []


def test_follow_up_appends_sequence_and_passes_history():
    uc, repo, orch = _uc()
    first = uc.execute(workspace_id="ws1", message="call centers", user_id="u1")

    second = uc.execute(
        workspace_id="ws1",
        message="solo Guayas",
        conversation_id=first.conversation.id,
        user_id="u1",
    )

    conv = repo.saved[first.conversation.id]
    assert second.conversation.id == first.conversation.id
    assert [m.seq for m in conv.messages] == [1, 2, 3, 4]
    assert [m.role for m in conv.messages] == ["user", "assistant", "user", "assistant"]
    # The orchestrator received the previous turns as history, in order.
    history = orch.calls[1][1]
    assert [m.seq for m in history] == [1, 2]
    assert history[0].content == "call centers"
    # Title was set on turn 1 and stays.
    assert conv.title == "Hilo de prueba"


def test_title_falls_back_to_message_when_planner_gives_none():
    uc, repo, _ = _uc(orch=_StubOrchestrator(title=""))

    out = uc.execute(workspace_id="ws1", message="empresas de software en Quito")

    assert repo.saved[out.conversation.id].title == "empresas de software en Quito"


def test_foreign_workspace_thread_looks_nonexistent():
    uc, repo, _ = _uc()
    theirs = SearchConversation(workspace_id="ws2")
    repo.save(theirs)

    with pytest.raises(NotFoundError):
        uc.execute(workspace_id="ws1", message="hola", conversation_id=theirs.id)
    with pytest.raises(NotFoundError):
        uc.get_conversation("ws1", theirs.id)


def test_unknown_conversation_id_is_404_not_a_new_thread():
    uc, repo, _ = _uc()

    with pytest.raises(NotFoundError):
        uc.execute(workspace_id="ws1", message="hola", conversation_id="nope")
    assert repo.saved == {}  # nothing was silently created


def test_empty_message_is_rejected():
    uc, _, orch = _uc()

    with pytest.raises(ValidationError):
        uc.execute(workspace_id="ws1", message="   ")
    assert orch.calls == []


def test_history_is_capped_to_the_last_n_messages():
    uc, repo, orch = _uc()
    conv = None
    for i in range(6):  # 6 turns → 12 messages
        out = uc.execute(
            workspace_id="ws1",
            message=f"mensaje {i}",
            conversation_id=conv.id if conv else None,
        )
        conv = out.conversation

    # Default cap is 8: the 7th call sees only the last 8 of 12 messages.
    last_history = orch.calls[-1][1]
    assert len(last_history) == 8
    assert last_history[0].seq == 3  # 12 stored at call time → 10 before turn 6… seq 3..10


def test_workspace_and_user_reach_an_orchestrator_that_accepts_them():
    """The investigation needs the workspace; legacy run(message, history)
    stand-ins (the stub above) keep working because the keywords are only
    passed when the orchestrator declares them."""

    class _CtxOrchestrator(_StubOrchestrator):
        def run(self, message, history=(), *, workspace_id=None, user_id=None):
            self.ctx = (workspace_id, user_id)
            return super().run(message, history)

    orch = _CtxOrchestrator()
    uc, _, _ = _uc(orch=orch)
    uc.execute(workspace_id="ws1", message="investiga a ACME", user_id="u1")
    assert orch.ctx == ("ws1", "u1")
