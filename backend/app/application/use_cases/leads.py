from __future__ import annotations

from ...domain.entities.engagement import Engagement
from ...domain.entities.lead import Lead
from ...domain.entities.lead_enrichment import LeadEnrichment
from ...domain.entities.linkedin_post import LinkedInPost
from ...domain.services.deduplication import dedup_key, merge_into
from ...domain.services.relevance import classify_relevance
from ...domain.services.scoring_policy import LeadScoringPolicy, ScoringSignals
from ...domain.value_objects.enums import (
    EngagementType,
    LeadStatus,
    PipelineStage,
    Sentiment,
)
from ...domain.repositories.lead_repository import LeadFilter, LeadRepository
from ..dto.external import ImportSummary, LeadImport
from ..errors import NotFoundError
from ..ports.enrichment import EnrichmentPort
from ..ports.sentiment import SentimentPort


class AnalyzeCommentSentiment:
    """Objective #7 — classify comment sentiment (positive/neutral/negative)."""

    def __init__(self, sentiment: SentimentPort) -> None:
        self._sentiment = sentiment

    def execute(self, text: str | None) -> Sentiment:
        return self._sentiment.analyze(text)


class NormalizeAndDeduplicateLeads:
    """Objective #4 — turn engagers into normalized, deduplicated leads.

    Dedupes within the batch and against existing leads in the workspace.
    """

    def __init__(self, leads: LeadRepository) -> None:
        self._leads = leads

    def execute(
        self,
        engagements: list[Engagement],
        posts: list[LinkedInPost],
        workspace_id: str,
    ) -> list[Lead]:
        post_by_id = {p.id: p for p in posts}
        by_key: dict[str, Lead] = {}

        for eng in engagements:
            name = (eng.actor_name or "").strip()
            if not name:
                continue
            key = dedup_key(eng.actor_profile_url, name)
            post = post_by_id.get(eng.post_id)

            candidate = Lead(
                workspace_id=workspace_id,
                full_name=name,
                dedup_key=key,
                linkedin_url=eng.actor_profile_url,
                headline=eng.actor_headline,
                source_post_id=eng.post_id,
                source_engagement_id=eng.id,
                sales_profile_id=post.sales_profile_id if post else None,
                sentiment=eng.sentiment,
            )

            if key in by_key:
                merge_into(by_key[key], candidate)
            else:
                existing = self._leads.find_by_dedup_key(workspace_id, key)
                lead = existing or candidate
                if existing:
                    merge_into(lead, candidate)
                by_key[key] = lead

            # Prefer sentiment coming from an actual comment.
            lead = by_key[key]
            if eng.sentiment and (lead.sentiment is None or eng.type == EngagementType.COMMENT):
                lead.sentiment = eng.sentiment

        return list(by_key.values())


class EnrichLead:
    """Objective #5 — enrich a lead with public/provider data."""

    def __init__(self, enrichment: EnrichmentPort) -> None:
        self._enrichment = enrichment

    def execute(self, lead: Lead) -> Lead:
        result = self._enrichment.enrich(
            full_name=lead.full_name,
            linkedin_url=lead.linkedin_url,
            company=lead.company,
            headline=lead.headline,
        )
        lead.attach_enrichment(
            LeadEnrichment(
                lead_id=lead.id,
                email=result.email,
                phone=result.phone,
                company=result.company,
                company_domain=result.company_domain,
                company_size=result.company_size,
                industry=result.industry,
                seniority=result.seniority,
                country=result.country,
                source=result.source,
                confidence=result.confidence,
                raw=result.raw,
            )
        )
        return lead


class ScoreLead:
    """Objectives #6 + #8 — classify relevance and compute the lead score."""

    def __init__(self, policy: LeadScoringPolicy) -> None:
        self._policy = policy

    def execute(
        self,
        lead: Lead,
        *,
        topic: str,
        icp_keywords: list[str] | None = None,
        engagement_type: EngagementType | None = None,
        topic_relevance: float = 0.0,
    ) -> Lead:
        text = " ".join(filter(None, [lead.headline, lead.company]))
        relevance = classify_relevance(text, topic, icp_keywords)
        lead.set_relevance(relevance.relevant, relevance.reason)

        enr = lead.enrichment
        signals = ScoringSignals(
            relevant=lead.relevant,
            sentiment=lead.sentiment,
            seniority=enr.seniority if enr else None,
            engagement_type=engagement_type,
            enrichment_completeness=enr.completeness if enr else 0.0,
            has_email=bool(enr and enr.email),
            topic_relevance=topic_relevance,
        )
        lead.attach_score(self._policy.compute(lead.id, signals))
        return lead


class ListLeads:
    def __init__(self, leads: LeadRepository) -> None:
        self._leads = leads

    def execute(self, flt: LeadFilter) -> list[Lead]:
        return self._leads.list(flt)


class GetLead:
    def __init__(self, leads: LeadRepository) -> None:
        self._leads = leads

    def execute(self, lead_id: str, workspace_id: str) -> Lead:
        lead = self._leads.get(lead_id)
        # Treat a cross-workspace lead as non-existent so we don't leak which
        # ids belong to other tenants.
        if not lead or lead.workspace_id != workspace_id:
            raise NotFoundError(f"Lead {lead_id} not found")
        return lead


class UpdateLead:
    def __init__(self, leads: LeadRepository) -> None:
        self._leads = leads

    def execute(
        self,
        lead_id: str,
        workspace_id: str,
        *,
        status: LeadStatus | None = None,
        stage: PipelineStage | None = None,
        tags: list[str] | None = None,
        relevant: bool | None = None,
    ) -> Lead:
        lead = self._leads.get(lead_id)
        if not lead or lead.workspace_id != workspace_id:
            raise NotFoundError(f"Lead {lead_id} not found")
        if status is not None:
            lead.change_status(status)
        if stage is not None:
            lead.pipeline_stage = stage
            lead.touch()
        if tags is not None:
            lead.tags = tags
            lead.touch()
        if relevant is not None:
            lead.set_relevance(relevant, "Manual override")
        return self._leads.update(lead)


class ImportLeads:
    """Create leads from an external list (discovery results, CSV, etc.).

    Dedupes against existing workspace leads by ``dedup_key``; attaches a
    minimal enrichment when an email is provided. With a scoring policy it
    also classifies relevance (when the caller knows it, e.g. from the
    company pipeline's AI research) and computes the lead score, so imported
    leads don't land in the CRM with every column empty.
    """

    def __init__(
        self,
        leads: LeadRepository,
        scoring_policy: LeadScoringPolicy | None = None,
    ) -> None:
        self._leads = leads
        self._policy = scoring_policy

    def execute(self, workspace_id: str, items: list[LeadImport]) -> ImportSummary:
        summary = ImportSummary(total=len(items))
        for it in items:
            name = (it.full_name or "").strip()
            if not name:
                continue
            key = dedup_key(it.linkedin_url, name, it.company)
            if self._leads.find_by_dedup_key(workspace_id, key):
                summary.skipped += 1
                continue
            lead = Lead(
                workspace_id=workspace_id,
                full_name=name,
                dedup_key=key,
                linkedin_url=(it.linkedin_url or None),
                headline=(it.headline or None),
                company=(it.company or None),
                location=(it.location or None),
                tags=list(it.tags or []),
                relevance_reason=(it.notes or None),
            )
            if it.email:
                lead.attach_enrichment(
                    LeadEnrichment(
                        lead_id=lead.id,
                        email=it.email,
                        company=(it.company or None),
                        source="import",
                        confidence=0.4,
                    )
                )
            if it.relevant is not None:
                lead.set_relevance(it.relevant, it.relevance_note or it.notes)
            if self._policy is not None:
                signals = ScoringSignals(
                    relevant=lead.relevant,
                    sentiment=lead.sentiment,
                    # The headline usually carries the title keywords
                    # (director/manager/...) when no explicit seniority came.
                    seniority=it.seniority or it.headline,
                    enrichment_completeness=(
                        lead.enrichment.completeness if lead.enrichment else 0.0
                    ),
                    has_email=bool(lead.enrichment and lead.enrichment.email),
                    topic_relevance=it.topic_relevance,
                )
                lead.attach_score(self._policy.compute(lead.id, signals))
            self._leads.add(lead)
            summary.created += 1
        return summary
