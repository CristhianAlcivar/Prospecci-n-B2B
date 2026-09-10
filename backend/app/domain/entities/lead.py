from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..clock import utcnow
from ..value_objects.enums import LeadStatus, PipelineStage, ScoreBand, Sentiment
from ..value_objects.identifiers import new_id
from .lead_enrichment import LeadEnrichment
from .lead_score import LeadScore

# Which pipeline stage a status maps to, so the kanban stays consistent.
_STATUS_TO_STAGE = {
    LeadStatus.NEW: PipelineStage.DISCOVERY,
    LeadStatus.QUALIFIED: PipelineStage.QUALIFICATION,
    LeadStatus.DISQUALIFIED: PipelineStage.CLOSED,
    LeadStatus.CONTACTED: PipelineStage.OUTREACH,
    LeadStatus.REPLIED: PipelineStage.CONVERSATION,
    LeadStatus.WON: PipelineStage.OPPORTUNITY,
    LeadStatus.LOST: PipelineStage.CLOSED,
}


@dataclass
class Lead:
    """Aggregate root for a prospect.

    Owns its current ``enrichment`` and ``score``; deduplicated via
    ``dedup_key`` (normalized LinkedIn URL or name+company fallback).
    """

    workspace_id: str
    full_name: str
    dedup_key: str
    linkedin_url: str | None = None
    headline: str | None = None
    company: str | None = None
    location: str | None = None
    source_post_id: str | None = None
    source_engagement_id: str | None = None
    sales_profile_id: str | None = None
    status: LeadStatus = LeadStatus.NEW
    pipeline_stage: PipelineStage = PipelineStage.DISCOVERY
    relevant: bool | None = None
    relevance_reason: str | None = None
    sentiment: Sentiment | None = None
    tags: list[str] = field(default_factory=list)
    enrichment: LeadEnrichment | None = None
    score: LeadScore | None = None
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)
    updated_at: datetime = field(default_factory=utcnow)
    last_activity_at: datetime | None = None

    # --- behaviour ---------------------------------------------------
    def touch(self) -> None:
        self.updated_at = utcnow()

    def change_status(self, new_status: LeadStatus) -> None:
        self.status = new_status
        self.pipeline_stage = _STATUS_TO_STAGE.get(new_status, self.pipeline_stage)
        self.touch()

    def set_relevance(self, relevant: bool, reason: str | None = None) -> None:
        self.relevant = relevant
        self.relevance_reason = reason
        if not relevant:
            self.change_status(LeadStatus.DISQUALIFIED)
        elif self.status == LeadStatus.NEW:
            self.change_status(LeadStatus.QUALIFIED)
        self.touch()

    def attach_enrichment(self, enrichment: LeadEnrichment) -> None:
        enrichment.lead_id = self.id
        self.enrichment = enrichment
        if enrichment.company and not self.company:
            self.company = enrichment.company
        self.touch()

    def attach_score(self, score: LeadScore) -> None:
        score.lead_id = self.id
        self.score = score
        self.touch()

    def register_activity(self) -> None:
        self.last_activity_at = utcnow()
        self.touch()

    # --- derived ----------------------------------------------------
    @property
    def score_value(self) -> int | None:
        return self.score.value if self.score else None

    @property
    def score_band(self) -> ScoreBand | None:
        return self.score.band if self.score else None
