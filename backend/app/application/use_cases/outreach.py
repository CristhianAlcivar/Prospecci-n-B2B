from __future__ import annotations

from ...domain.entities.message_draft import MessageDraft
from ...domain.repositories.lead_repository import LeadRepository
from ...domain.repositories.message_draft_repository import MessageDraftRepository
from ...domain.value_objects.enums import MessageDirection
from ..agents.conversation_memory_agent import ConversationMemoryAgent
from ..agents.outreach_agent import OutreachAgent
from ..dto.commands import GenerateDraftCommand
from ..errors import NotFoundError


class GenerateOutreachDraft:
    """Objective #10 — generate a SUGGESTED outreach message for a lead."""

    def __init__(
        self,
        leads: LeadRepository,
        drafts: MessageDraftRepository,
        outreach_agent: OutreachAgent,
        memory: ConversationMemoryAgent | None = None,
    ) -> None:
        self._leads = leads
        self._drafts = drafts
        self._agent = outreach_agent
        self._memory = memory

    def execute(self, cmd: GenerateDraftCommand) -> MessageDraft:
        lead = self._leads.get(cmd.lead_id)
        if not lead or lead.workspace_id != cmd.workspace_id:
            raise NotFoundError(f"Lead {cmd.lead_id} not found")

        draft = self._agent.generate(lead, cmd.channel, cmd.instructions)
        draft = self._drafts.add(draft)

        if self._memory is not None:
            self._memory.record(
                lead.id,
                lead.workspace_id,
                MessageDirection.OUTBOUND,
                draft.content,
                author="OutreachAgent",
                draft_id=draft.id,
            )
        lead.register_activity()
        self._leads.update(lead)
        return draft


class ListLeadDrafts:
    def __init__(self, drafts: MessageDraftRepository) -> None:
        self._drafts = drafts

    def execute(self, lead_id: str) -> list[MessageDraft]:
        return self._drafts.list_by_lead(lead_id)


class ListDrafts:
    def __init__(self, drafts: MessageDraftRepository) -> None:
        self._drafts = drafts

    def execute(self, workspace_id: str, status: str | None = None) -> list[MessageDraft]:
        return self._drafts.list_by_workspace(workspace_id, status=status)


class _DraftTransition:
    def __init__(self, drafts: MessageDraftRepository) -> None:
        self._drafts = drafts

    def _get(self, draft_id: str, workspace_id: str) -> MessageDraft:
        draft = self._drafts.get(draft_id)
        # Hide drafts from other workspaces behind a 404.
        if not draft or draft.workspace_id != workspace_id:
            raise NotFoundError(f"Draft {draft_id} not found")
        return draft


class ApproveDraft(_DraftTransition):
    """Human-in-the-loop gate: only an approved draft may ever be sent."""

    def execute(self, draft_id: str, workspace_id: str) -> MessageDraft:
        draft = self._get(draft_id, workspace_id)
        draft.approve()
        return self._drafts.update(draft)


class RejectDraft(_DraftTransition):
    def execute(self, draft_id: str, workspace_id: str) -> MessageDraft:
        draft = self._get(draft_id, workspace_id)
        draft.reject()
        return self._drafts.update(draft)
