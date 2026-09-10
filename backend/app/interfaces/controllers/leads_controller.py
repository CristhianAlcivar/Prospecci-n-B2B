from __future__ import annotations

from ...application.dto.commands import GenerateDraftCommand
from ...application.dto.external import LeadImport
from ...container import Container
from ...domain.repositories.lead_repository import LeadFilter
from ...domain.value_objects.enums import (
    DraftChannel,
    LeadStatus,
    PipelineStage,
)
from ..schemas.drafts import DraftOut, GenerateDraftRequest
from ..schemas.leads import (
    LeadDetailOut,
    LeadImportRequest,
    LeadImportResultOut,
    LeadOut,
    LeadUpdateRequest,
)


class LeadsController:
    def __init__(self, container: Container, workspace_id: str) -> None:
        self._c = container
        self._ws = workspace_id

    def list(
        self,
        *,
        status: str | None = None,
        stage: str | None = None,
        relevant: bool | None = None,
        min_score: int | None = None,
        search: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[LeadOut]:
        flt = LeadFilter(
            workspace_id=self._ws,
            status=LeadStatus(status) if status else None,
            stage=PipelineStage(stage) if stage else None,
            relevant=relevant,
            min_score=min_score,
            search=search,
            limit=limit,
            offset=offset,
        )
        return [LeadOut.from_entity(lead) for lead in self._c.list_leads_uc.execute(flt)]

    def get(self, lead_id: str) -> LeadDetailOut:
        lead = self._c.get_lead_uc.execute(lead_id, self._ws)
        drafts = self._c.list_lead_drafts_uc.execute(lead_id)
        conversations = self._c.conversations_repo.list_by_lead(lead_id)
        conversation = conversations[0] if conversations else None
        return LeadDetailOut.from_parts(lead, drafts, conversation)

    def update(self, lead_id: str, body: LeadUpdateRequest) -> LeadDetailOut:
        self._c.update_lead_uc.execute(
            lead_id,
            self._ws,
            status=LeadStatus(body.status) if body.status else None,
            stage=PipelineStage(body.pipeline_stage) if body.pipeline_stage else None,
            tags=body.tags,
            relevant=body.relevant,
        )
        return self.get(lead_id)

    def enrich(self, lead_id: str) -> LeadDetailOut:
        # Run the configured enrichment provider (mock / apollo / http) against
        # an existing lead and persist the result. Workspace-checked via get.
        lead = self._c.get_lead_uc.execute(lead_id, self._ws)
        self._c.enrich_uc.execute(lead)
        self._c.leads_repo.update(lead)
        return self.get(lead_id)

    def generate_draft(self, lead_id: str, body: GenerateDraftRequest) -> DraftOut:
        cmd = GenerateDraftCommand(
            lead_id=lead_id,
            workspace_id=self._ws,
            channel=DraftChannel(body.channel),
            instructions=body.instructions,
        )
        return DraftOut.from_entity(self._c.generate_draft_uc.execute(cmd))

    def import_leads(self, body: LeadImportRequest) -> LeadImportResultOut:
        items = [
            LeadImport(
                full_name=i.full_name,
                headline=i.headline,
                company=i.company,
                linkedin_url=i.linkedin_url,
                email=i.email,
                location=i.location,
                tags=i.tags,
                notes=i.notes,
            )
            for i in body.leads
        ]
        s = self._c.import_leads_uc.execute(self._ws, items)
        return LeadImportResultOut(total=s.total, created=s.created, skipped=s.skipped)

    def list_drafts(self, status: str | None = None) -> list[DraftOut]:
        drafts = self._c.list_drafts_uc.execute(self._ws, status)
        return [DraftOut.from_entity(d) for d in drafts]

    def approve_draft(self, draft_id: str) -> DraftOut:
        return DraftOut.from_entity(self._c.approve_draft_uc.execute(draft_id, self._ws))

    def reject_draft(self, draft_id: str) -> DraftOut:
        return DraftOut.from_entity(self._c.reject_draft_uc.execute(draft_id, self._ws))
