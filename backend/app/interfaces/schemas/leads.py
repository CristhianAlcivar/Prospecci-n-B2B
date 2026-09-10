from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ...domain.entities.conversation import Conversation
from ...domain.entities.lead import Lead
from ...domain.entities.lead_enrichment import LeadEnrichment
from ...domain.entities.lead_score import LeadScore
from ...domain.entities.message_draft import MessageDraft
from ...domain.services.interaction_timeline import (
    InteractionTimeline,
    TimelineEvent,
    TimelineParticipant,
    build_interaction_timeline,
)
from .drafts import DraftOut


class LeadScoreOut(BaseModel):
    value: int
    band: str
    breakdown: dict[str, float]
    rationale: str
    model: str

    @classmethod
    def from_entity(cls, s: LeadScore) -> "LeadScoreOut":
        return cls(
            value=s.value,
            band=s.band.value,
            breakdown=s.breakdown,
            rationale=s.rationale,
            model=s.model,
        )


class LeadEnrichmentOut(BaseModel):
    email: str | None
    phone: str | None
    company: str | None
    company_domain: str | None
    company_size: str | None
    industry: str | None
    seniority: str | None
    country: str | None
    source: str
    confidence: float
    completeness: float

    @classmethod
    def from_entity(cls, e: LeadEnrichment) -> "LeadEnrichmentOut":
        return cls(
            email=e.email,
            phone=e.phone,
            company=e.company,
            company_domain=e.company_domain,
            company_size=e.company_size,
            industry=e.industry,
            seniority=e.seniority,
            country=e.country,
            source=e.source,
            confidence=e.confidence,
            completeness=round(e.completeness, 2),
        )


class LeadOut(BaseModel):
    id: str
    full_name: str
    linkedin_url: str | None
    headline: str | None
    company: str | None
    location: str | None
    status: str
    pipeline_stage: str
    relevant: bool | None
    relevance_reason: str | None
    sentiment: str | None
    score: int | None
    score_band: str | None
    tags: list[str]
    sales_profile_id: str | None
    created_at: datetime
    updated_at: datetime
    last_activity_at: datetime | None

    @classmethod
    def from_entity(cls, lead: Lead) -> "LeadOut":
        return cls(
            id=lead.id,
            full_name=lead.full_name,
            linkedin_url=lead.linkedin_url,
            headline=lead.headline,
            company=lead.company,
            location=lead.location,
            status=lead.status.value,
            pipeline_stage=lead.pipeline_stage.value,
            relevant=lead.relevant,
            relevance_reason=lead.relevance_reason,
            sentiment=lead.sentiment.value if lead.sentiment else None,
            score=lead.score_value,
            score_band=lead.score_band.value if lead.score_band else None,
            tags=lead.tags,
            sales_profile_id=lead.sales_profile_id,
            created_at=lead.created_at,
            updated_at=lead.updated_at,
            last_activity_at=lead.last_activity_at,
        )


class TimelineItemOut(BaseModel):
    direction: str
    author: str
    content: str
    created_at: datetime
    draft_id: str | None


class TimelineEventOut(BaseModel):
    """One marker on a participant's lane. ``ends_at`` turns it into a segment."""

    at: datetime
    ends_at: datetime | None
    kind: str
    label: str
    detail: str
    channel: str | None
    status: str | None
    draft_id: str | None
    duration_seconds: float | None

    @classmethod
    def from_entity(cls, e: TimelineEvent) -> "TimelineEventOut":
        return cls(
            at=e.at,
            ends_at=e.ends_at,
            kind=e.kind.value,
            label=e.label,
            detail=e.detail,
            channel=e.channel,
            status=e.status,
            draft_id=e.draft_id,
            duration_seconds=e.duration_seconds,
        )


class TimelineParticipantOut(BaseModel):
    key: str
    name: str
    role: str
    first_at: datetime | None
    last_at: datetime | None
    events: list[TimelineEventOut]

    @classmethod
    def from_entity(cls, p: TimelineParticipant) -> "TimelineParticipantOut":
        return cls(
            key=p.key,
            name=p.name,
            role=p.role.value,
            first_at=p.first_at,
            last_at=p.last_at,
            events=[TimelineEventOut.from_entity(e) for e in p.events],
        )


class InteractionTimelineOut(BaseModel):
    """Per-participant lanes over a shared axis (Genesys-style interaction view)."""

    started_at: datetime | None
    ended_at: datetime | None
    duration_seconds: float | None
    event_count: int
    participants: list[TimelineParticipantOut]

    @classmethod
    def from_entity(cls, t: InteractionTimeline) -> "InteractionTimelineOut":
        return cls(
            started_at=t.started_at,
            ended_at=t.ended_at,
            duration_seconds=t.duration_seconds,
            event_count=t.event_count,
            participants=[TimelineParticipantOut.from_entity(p) for p in t.participants],
        )


class LeadDetailOut(LeadOut):
    enrichment: LeadEnrichmentOut | None
    score_detail: LeadScoreOut | None
    drafts: list[DraftOut]
    timeline: list[TimelineItemOut]
    # Same facts as `timeline`, regrouped by who acted — see interaction_timeline.
    interaction_timeline: InteractionTimelineOut

    @classmethod
    def from_parts(
        cls,
        lead: Lead,
        drafts: list[MessageDraft],
        conversation: Conversation | None,
    ) -> "LeadDetailOut":
        base = LeadOut.from_entity(lead).model_dump()
        timeline = []
        if conversation:
            timeline = [
                TimelineItemOut(
                    direction=m.direction.value,
                    author=m.author,
                    content=m.content,
                    created_at=m.created_at,
                    draft_id=m.draft_id,
                )
                for m in conversation.messages
            ]
        return cls(
            **base,
            enrichment=LeadEnrichmentOut.from_entity(lead.enrichment) if lead.enrichment else None,
            score_detail=LeadScoreOut.from_entity(lead.score) if lead.score else None,
            drafts=[DraftOut.from_entity(d) for d in drafts],
            timeline=timeline,
            interaction_timeline=InteractionTimelineOut.from_entity(
                build_interaction_timeline(lead, drafts, conversation)
            ),
        )


class LeadUpdateRequest(BaseModel):
    status: str | None = None
    pipeline_stage: str | None = None
    tags: list[str] | None = None
    relevant: bool | None = None


class LeadImportItem(BaseModel):
    full_name: str
    headline: str | None = None
    company: str | None = None
    linkedin_url: str | None = None
    email: str | None = None
    location: str | None = None
    tags: list[str] = Field(default_factory=list)
    notes: str | None = None


class LeadImportRequest(BaseModel):
    leads: list[LeadImportItem] = Field(default_factory=list)


class LeadImportResultOut(BaseModel):
    total: int
    created: int
    skipped: int
