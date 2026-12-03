"""ORM <-> domain entity mapping. Keeps persistence types out of the
domain and lets the API serialize entities, never ORM rows.
"""
from __future__ import annotations

from datetime import datetime

from ...domain.entities.agent_run import AgentRun, NodeState
from ...domain.entities.conversation import Conversation, ConversationMessage
from ...domain.entities.engagement import Engagement
from ...domain.entities.interest_filter import InterestFilter
from ...domain.entities.knowledge_document import KnowledgeDocument
from ...domain.entities.company_person import CompanyPerson
from ...domain.entities.ec_company import EcCompany
from ...domain.entities.lead import Lead
from ...domain.entities.lead_enrichment import LeadEnrichment
from ...domain.entities.lead_score import LeadScore
from ...domain.entities.linkedin_post import LinkedInPost
from ...domain.entities.message_draft import MessageDraft
from ...domain.entities.sales_profile import SalesProfile
from ...domain.entities.search_conversation import (
    SearchChatMessage,
    SearchConversation,
)
from ...domain.entities.sales_activity import SalesActivity
from ...domain.entities.sales_project import SalesProject
from ...domain.entities.sales_task import SalesTask
from ...domain.entities.target_company import KeyContact, TargetCompany
from ...domain.services.sales_process import as_utc
from ...domain.value_objects.enums import (
    AgentRunStatus,
    DraftChannel,
    DraftStatus,
    EngagementType,
    KnowledgeType,
    LeadStatus,
    MessageDirection,
    PipelineStage,
    ScoreBand,
    Sentiment,
)
from ..database import models as m


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def _parse_dt(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


# --- SalesProfile -------------------------------------------------------
def profile_to_entity(row: m.SalesProfileModel) -> SalesProfile:
    profile = SalesProfile.__new__(SalesProfile)  # bypass URL re-validation
    profile.id = row.id
    profile.workspace_id = row.workspace_id
    profile.profile_url = row.profile_url
    profile.name = row.name
    profile.topic = row.topic
    profile.active = row.active
    profile.notes = row.notes
    profile.created_at = row.created_at
    profile.updated_at = row.updated_at
    profile.last_run_at = row.last_run_at
    return profile


def profile_to_model(profile: SalesProfile) -> m.SalesProfileModel:
    return m.SalesProfileModel(
        id=profile.id,
        workspace_id=profile.workspace_id,
        profile_url=profile.profile_url,
        name=profile.name,
        topic=profile.topic,
        active=profile.active,
        notes=profile.notes,
        created_at=profile.created_at,
        updated_at=profile.updated_at,
        last_run_at=profile.last_run_at,
    )


# --- LinkedInPost -------------------------------------------------------
def post_to_model(post: LinkedInPost) -> m.LinkedInPostModel:
    return m.LinkedInPostModel(
        id=post.id,
        sales_profile_id=post.sales_profile_id,
        workspace_id=post.workspace_id,
        post_url=post.post_url,
        author_name=post.author_name,
        content=post.content,
        posted_at=post.posted_at,
        topic_relevance=post.topic_relevance,
        matched_topic=post.matched_topic,
        engagement_count=post.engagement_count,
        discovered_at=post.discovered_at,
        raw=post.raw,
    )


def post_to_entity(row: m.LinkedInPostModel) -> LinkedInPost:
    return LinkedInPost(
        id=row.id,
        sales_profile_id=row.sales_profile_id,
        workspace_id=row.workspace_id,
        post_url=row.post_url,
        author_name=row.author_name,
        content=row.content,
        posted_at=row.posted_at,
        topic_relevance=row.topic_relevance,
        matched_topic=row.matched_topic,
        engagement_count=row.engagement_count,
        discovered_at=row.discovered_at,
        raw=row.raw or {},
    )


# --- Engagement ---------------------------------------------------------
def engagement_to_model(e: Engagement) -> m.EngagementModel:
    return m.EngagementModel(
        id=e.id,
        post_id=e.post_id,
        workspace_id=e.workspace_id,
        actor_name=e.actor_name,
        actor_profile_url=e.actor_profile_url,
        actor_headline=e.actor_headline,
        type=e.type.value,
        comment_text=e.comment_text,
        sentiment=e.sentiment.value if e.sentiment else None,
        occurred_at=e.occurred_at,
        created_at=e.created_at,
        raw=e.raw,
    )


def engagement_to_entity(row: m.EngagementModel) -> Engagement:
    return Engagement(
        id=row.id,
        post_id=row.post_id,
        workspace_id=row.workspace_id,
        actor_name=row.actor_name,
        actor_profile_url=row.actor_profile_url,
        actor_headline=row.actor_headline,
        type=EngagementType(row.type),
        comment_text=row.comment_text,
        sentiment=Sentiment(row.sentiment) if row.sentiment else None,
        occurred_at=row.occurred_at,
        created_at=row.created_at,
        raw=row.raw or {},
    )


# --- Lead aggregate -----------------------------------------------------
def lead_to_entity(
    row: m.LeadModel,
    enrichment: m.LeadEnrichmentModel | None = None,
    score: m.LeadScoreModel | None = None,
) -> Lead:
    lead = Lead(
        id=row.id,
        workspace_id=row.workspace_id,
        full_name=row.full_name,
        dedup_key=row.dedup_key,
        linkedin_url=row.linkedin_url,
        headline=row.headline,
        company=row.company,
        location=row.location,
        source_post_id=row.source_post_id,
        source_engagement_id=row.source_engagement_id,
        sales_profile_id=row.sales_profile_id,
        status=LeadStatus(row.status),
        pipeline_stage=PipelineStage(row.pipeline_stage),
        relevant=row.relevant,
        relevance_reason=row.relevance_reason,
        sentiment=Sentiment(row.sentiment) if row.sentiment else None,
        tags=list(row.tags or []),
        created_at=row.created_at,
        updated_at=row.updated_at,
        last_activity_at=row.last_activity_at,
    )
    if enrichment is not None:
        lead.enrichment = LeadEnrichment(
            id=enrichment.id,
            lead_id=enrichment.lead_id,
            email=enrichment.email,
            phone=enrichment.phone,
            company=enrichment.company,
            company_domain=enrichment.company_domain,
            company_size=enrichment.company_size,
            industry=enrichment.industry,
            seniority=enrichment.seniority,
            country=enrichment.country,
            source=enrichment.source,
            confidence=enrichment.confidence,
            created_at=enrichment.created_at,
            raw=enrichment.raw or {},
        )
    if score is not None:
        lead.score = LeadScore(
            id=score.id,
            lead_id=score.lead_id,
            value=score.value,
            band=ScoreBand(score.band),
            breakdown=score.breakdown or {},
            rationale=score.rationale,
            model=score.model,
            created_at=score.created_at,
        )
    return lead


def lead_to_model(lead: Lead) -> m.LeadModel:
    return m.LeadModel(
        id=lead.id,
        workspace_id=lead.workspace_id,
        full_name=lead.full_name,
        dedup_key=lead.dedup_key,
        linkedin_url=lead.linkedin_url,
        headline=lead.headline,
        company=lead.company,
        location=lead.location,
        source_post_id=lead.source_post_id,
        source_engagement_id=lead.source_engagement_id,
        sales_profile_id=lead.sales_profile_id,
        status=lead.status.value,
        pipeline_stage=lead.pipeline_stage.value,
        relevant=lead.relevant,
        relevance_reason=lead.relevance_reason,
        sentiment=lead.sentiment.value if lead.sentiment else None,
        tags=list(lead.tags),
        current_score=lead.score_value,
        score_band=lead.score_band.value if lead.score_band else None,
        created_at=lead.created_at,
        updated_at=lead.updated_at,
        last_activity_at=lead.last_activity_at,
    )


def enrichment_to_model(e: LeadEnrichment) -> m.LeadEnrichmentModel:
    return m.LeadEnrichmentModel(
        id=e.id,
        lead_id=e.lead_id,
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
        created_at=e.created_at,
        raw=e.raw,
    )


def score_to_model(s: LeadScore) -> m.LeadScoreModel:
    return m.LeadScoreModel(
        id=s.id,
        lead_id=s.lead_id,
        value=s.value,
        band=s.band.value,
        breakdown=s.breakdown,
        rationale=s.rationale,
        model=s.model,
        created_at=s.created_at,
    )


# --- Conversation -------------------------------------------------------
def conversation_to_entity(
    row: m.ConversationModel, messages: list[m.ConversationMessageModel]
) -> Conversation:
    conv = Conversation(
        id=row.id,
        lead_id=row.lead_id,
        workspace_id=row.workspace_id,
        channel=DraftChannel(row.channel),
        summary=row.summary,
        status=row.status,
        created_at=row.created_at,
        updated_at=row.updated_at,
        last_interaction_at=row.last_interaction_at,
    )
    conv.messages = [
        ConversationMessage(
            id=msg.id,
            conversation_id=msg.conversation_id,
            direction=MessageDirection(msg.direction),
            content=msg.content,
            author=msg.author,
            draft_id=msg.draft_id,
            created_at=msg.created_at,
        )
        for msg in messages
    ]
    return conv


# --- SearchConversation (conversational company search) -----------------
def search_conversation_to_entity(
    row: m.SearchConversationModel, messages: list[m.SearchChatMessageModel]
) -> SearchConversation:
    conv = SearchConversation(
        id=row.id,
        workspace_id=row.workspace_id,
        created_by=row.created_by,
        title=row.title,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )
    conv.messages = [
        SearchChatMessage(
            id=msg.id,
            conversation_id=msg.conversation_id,
            seq=msg.seq,
            role=msg.role,
            content=msg.content,
            payload=msg.payload,
            created_at=msg.created_at,
        )
        for msg in messages
    ]
    return conv


# --- MessageDraft -------------------------------------------------------
def draft_to_model(d: MessageDraft, workspace_id: str) -> m.MessageDraftModel:
    return m.MessageDraftModel(
        id=d.id,
        lead_id=d.lead_id,
        workspace_id=workspace_id,
        channel=d.channel.value,
        status=d.status.value,
        content=d.content,
        rationale=d.rationale,
        created_by=d.created_by,
        variant=d.variant,
        conversation_id=d.conversation_id,
        created_at=d.created_at,
        updated_at=d.updated_at,
        approved_at=d.approved_at,
        sent_at=d.sent_at,
    )


def draft_to_entity(row: m.MessageDraftModel) -> MessageDraft:
    return MessageDraft(
        id=row.id,
        lead_id=row.lead_id,
        workspace_id=row.workspace_id,
        channel=DraftChannel(row.channel),
        content=row.content,
        rationale=row.rationale,
        created_by=row.created_by,
        variant=row.variant,
        status=DraftStatus(row.status),
        conversation_id=row.conversation_id,
        created_at=row.created_at,
        updated_at=row.updated_at,
        approved_at=row.approved_at,
        sent_at=row.sent_at,
    )


# --- KnowledgeDocument --------------------------------------------------
def knowledge_to_model(d: KnowledgeDocument) -> m.KnowledgeDocumentModel:
    return m.KnowledgeDocumentModel(
        id=d.id,
        workspace_id=d.workspace_id,
        title=d.title,
        content=d.content,
        doc_type=d.doc_type.value,
        source=d.source,
        chunk_count=d.chunk_count,
        doc_metadata=d.metadata,
        created_at=d.created_at,
        updated_at=d.updated_at,
    )


def knowledge_to_entity(row: m.KnowledgeDocumentModel) -> KnowledgeDocument:
    return KnowledgeDocument(
        id=row.id,
        workspace_id=row.workspace_id,
        title=row.title,
        content=row.content,
        doc_type=KnowledgeType(row.doc_type),
        source=row.source,
        chunk_count=row.chunk_count,
        metadata=row.doc_metadata or {},
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


# --- AgentRun -----------------------------------------------------------
def agent_run_to_model(run: AgentRun) -> m.AgentRunModel:
    return m.AgentRunModel(
        id=run.id,
        workspace_id=run.workspace_id,
        workflow=run.workflow,
        trigger=run.trigger,
        status=run.status.value,
        params=run.params,
        stats=run.stats,
        nodes=[_node_to_dict(n) for n in run.nodes],
        error=run.error,
        created_at=run.created_at,
        started_at=run.started_at,
        finished_at=run.finished_at,
    )


def agent_run_to_entity(row: m.AgentRunModel) -> AgentRun:
    run = AgentRun(
        id=row.id,
        workspace_id=row.workspace_id,
        workflow=row.workflow,
        trigger=row.trigger,
        status=AgentRunStatus(row.status),
        params=row.params or {},
        stats=row.stats or {},
        error=row.error,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
    )
    run.nodes = [_node_from_dict(d) for d in (row.nodes or [])]
    return run


# --- TargetCompany ------------------------------------------------------
def target_company_to_model(c: TargetCompany) -> m.TargetCompanyModel:
    return m.TargetCompanyModel(
        id=c.id,
        workspace_id=c.workspace_id,
        domain=c.domain,
        name=c.name,
        industry=c.industry,
        size=c.size,
        technologies=list(c.technologies),
        tech_category=c.tech_category,
        tech_verdict=c.tech_verdict,
        key_contacts=[_contact_to_dict(k) for k in c.key_contacts],
        qualification_score=c.qualification_score,
        status=c.status,
        source_filter=c.source_filter,
        research_summary=c.research_summary or None,
        fit_reason=c.fit_reason or None,
        suggested_approach=c.suggested_approach or None,
        fit_score=c.fit_score,
        researched_at=c.researched_at,
        research_evidence=list(c.research_evidence or []),
        evidence_collected_at=c.evidence_collected_at,
        employee_count=c.employee_count,
        annual_revenue=c.annual_revenue,
        founded_year=c.founded_year,
        firmographics=dict(c.firmographics or {}),
        enriched_at=c.enriched_at,
        enrichment_source=c.enrichment_source,
        pain_hypothesis=c.pain_hypothesis or None,
        value_hypothesis=c.value_hypothesis or None,
        discovery_questions=list(c.discovery_questions or []),
        brief_generated_at=c.brief_generated_at,
        outreach=dict(c.outreach or {}),
        outreach_generated_at=c.outreach_generated_at,
        buy_signals=list(c.buy_signals or []),
        signal_score=c.signal_score,
        signals_summary=c.signals_summary or None,
        signals_checked_at=c.signals_checked_at,
        last_band=c.last_band,
        prepared_at=c.prepared_at,
        contacted_at=c.contacted_at,
        contact_channel=c.contact_channel,
        contact_note=c.contact_note or None,
        sales_stage=c.sales_stage or None,
        stage_changed_at=c.stage_changed_at,
        lost_reason=c.lost_reason or None,
        client_since=c.client_since,
        discovered_at=c.discovered_at,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def target_company_to_entity(row: m.TargetCompanyModel) -> TargetCompany:
    # Datetimes are normalized to aware UTC: SQLite hands them back naive and
    # the API would then serialize them without zone (read as local time).
    return TargetCompany(
        id=row.id,
        workspace_id=row.workspace_id,
        domain=row.domain,
        name=row.name,
        industry=row.industry,
        size=row.size,
        technologies=list(row.technologies or []),
        tech_category=row.tech_category,
        tech_verdict=row.tech_verdict or "",
        key_contacts=[_contact_from_dict(d) for d in (row.key_contacts or [])],
        qualification_score=row.qualification_score,
        status=row.status,
        source_filter=row.source_filter,
        research_summary=row.research_summary or "",
        fit_reason=row.fit_reason or "",
        suggested_approach=row.suggested_approach or "",
        fit_score=row.fit_score,
        researched_at=as_utc(row.researched_at),
        research_evidence=list(row.research_evidence or []),
        evidence_collected_at=as_utc(row.evidence_collected_at),
        employee_count=row.employee_count,
        annual_revenue=row.annual_revenue,
        founded_year=row.founded_year,
        firmographics=dict(row.firmographics or {}),
        enriched_at=as_utc(row.enriched_at),
        enrichment_source=row.enrichment_source,
        pain_hypothesis=row.pain_hypothesis or "",
        value_hypothesis=row.value_hypothesis or "",
        discovery_questions=list(row.discovery_questions or []),
        brief_generated_at=as_utc(row.brief_generated_at),
        outreach=dict(row.outreach or {}),
        outreach_generated_at=as_utc(row.outreach_generated_at),
        buy_signals=list(row.buy_signals or []),
        signal_score=row.signal_score,
        signals_summary=row.signals_summary or "",
        signals_checked_at=as_utc(row.signals_checked_at),
        last_band=row.last_band,
        prepared_at=as_utc(row.prepared_at),
        contacted_at=as_utc(row.contacted_at),
        contact_channel=row.contact_channel,
        contact_note=row.contact_note or "",
        # NULL stays "" so the entity derives it on read (see TargetCompany.stage).
        sales_stage=row.sales_stage or "",
        stage_changed_at=as_utc(row.stage_changed_at),
        lost_reason=row.lost_reason or "",
        client_since=as_utc(row.client_since),
        discovered_at=as_utc(row.discovered_at),
        created_at=as_utc(row.created_at),
        updated_at=as_utc(row.updated_at),
    )


# --- Commercial process (activities, tasks, projects) ------------------
# Datetimes are normalized to aware UTC on read: SQLite hands them back
# naive, and the overdue / "today" rules compare against an aware now.
def sales_activity_to_model(a: SalesActivity) -> m.SalesActivityModel:
    return m.SalesActivityModel(
        id=a.id,
        workspace_id=a.workspace_id,
        company_id=a.company_id,
        project_id=a.project_id,
        type=a.type,
        summary=a.summary,
        outcome=a.outcome,
        contact_name=a.contact_name,
        occurred_at=a.occurred_at,
        created_by=a.created_by or None,
        created_at=a.created_at,
    )


def sales_activity_to_entity(row: m.SalesActivityModel) -> SalesActivity:
    return SalesActivity(
        id=row.id,
        workspace_id=row.workspace_id,
        company_id=row.company_id,
        project_id=row.project_id,
        type=row.type,
        summary=row.summary or "",
        outcome=row.outcome,
        contact_name=row.contact_name,
        occurred_at=as_utc(row.occurred_at),
        created_by=row.created_by or "",
        created_at=as_utc(row.created_at),
    )


def sales_task_to_model(t: SalesTask) -> m.SalesTaskModel:
    return m.SalesTaskModel(
        id=t.id,
        workspace_id=t.workspace_id,
        company_id=t.company_id,
        project_id=t.project_id,
        title=t.title,
        due_at=t.due_at,
        status=t.status,
        done_at=t.done_at,
        assigned_to=t.assigned_to or None,
        created_by=t.created_by or None,
        created_at=t.created_at,
        updated_at=t.updated_at,
    )


def sales_task_to_entity(row: m.SalesTaskModel) -> SalesTask:
    return SalesTask(
        id=row.id,
        workspace_id=row.workspace_id,
        company_id=row.company_id,
        project_id=row.project_id,
        title=row.title,
        due_at=as_utc(row.due_at),
        status=row.status,
        done_at=as_utc(row.done_at),
        assigned_to=row.assigned_to or "",
        created_by=row.created_by or "",
        created_at=as_utc(row.created_at),
        updated_at=as_utc(row.updated_at),
    )


def sales_project_to_model(p: SalesProject) -> m.SalesProjectModel:
    return m.SalesProjectModel(
        id=p.id,
        workspace_id=p.workspace_id,
        company_id=p.company_id,
        name=p.name,
        description=p.description or None,
        status=p.status,
        amount=p.amount,
        currency=p.currency,
        expected_close_date=p.expected_close_date,
        start_date=p.start_date,
        end_date=p.end_date,
        owner=p.owner or None,
        probability=p.probability,
        created_at=p.created_at,
        updated_at=p.updated_at,
        closed_at=p.closed_at,
    )


def sales_project_to_entity(row: m.SalesProjectModel) -> SalesProject:
    return SalesProject(
        id=row.id,
        workspace_id=row.workspace_id,
        company_id=row.company_id,
        name=row.name,
        description=row.description or "",
        status=row.status,
        amount=row.amount,
        currency=row.currency or "USD",
        expected_close_date=row.expected_close_date,
        start_date=row.start_date,
        end_date=row.end_date,
        owner=row.owner or "",
        probability=row.probability,
        created_at=as_utc(row.created_at),
        updated_at=as_utc(row.updated_at),
        closed_at=as_utc(row.closed_at),
    )


# --- CompanyPerson ------------------------------------------------------
def company_person_to_model(p: CompanyPerson) -> m.CompanyPersonModel:
    return m.CompanyPersonModel(
        id=p.id,
        workspace_id=p.workspace_id,
        company_id=p.company_id,
        name=p.name,
        title=p.title,
        seniority=p.seniority,
        department=p.department,
        location=p.location,
        email=p.email,
        phone=p.phone,
        linkedin_url=p.linkedin_url,
        photo_url=p.photo_url,
        headline=p.headline,
        details=dict(p.details or {}),
        source=p.source,
        created_at=p.created_at,
    )


def company_person_to_entity(row: m.CompanyPersonModel) -> CompanyPerson:
    return CompanyPerson(
        id=row.id,
        workspace_id=row.workspace_id,
        company_id=row.company_id,
        name=row.name,
        title=row.title,
        seniority=row.seniority,
        department=row.department,
        location=row.location,
        email=row.email,
        phone=row.phone,
        linkedin_url=row.linkedin_url,
        photo_url=row.photo_url,
        headline=row.headline,
        details=dict(row.details or {}),
        source=row.source,
        created_at=row.created_at,
    )


def _contact_to_dict(k: KeyContact) -> dict:
    return {
        "name": k.name,
        "title": k.title,
        "linkedin_url": k.linkedin_url,
        "email": k.email,
        "seniority": k.seniority,
    }


def _contact_from_dict(d: dict) -> KeyContact:
    return KeyContact(
        name=d.get("name", ""),
        title=d.get("title"),
        linkedin_url=d.get("linkedin_url"),
        email=d.get("email"),
        seniority=d.get("seniority"),
    )


# --- EcCompany (SuperCías open-data catalogue) --------------------------
def ec_company_to_model(c: EcCompany) -> m.EcCompanyModel:
    return m.EcCompanyModel(
        id=c.id,
        ruc=c.ruc,
        name=c.name,
        expediente=c.expediente,
        company_type=c.company_type,
        province=c.province,
        province_code=c.province_code,
        ciiu_code=c.ciiu_code,
        ciiu_section=c.ciiu_section,
        activity=c.activity,
        fiscal_year=c.fiscal_year,
        revenue=c.revenue,
        total_income=c.total_income,
        assets=c.assets,
        equity=c.equity,
        net_profit=c.net_profit,
        employees=c.employees,
        phone=c.phone,
        legal_status=c.legal_status,
        legal_rep_name=c.legal_rep_name,
        legal_rep_title=c.legal_rep_title,
        legal_rep_is_company=c.legal_rep_is_company,
        city=c.city,
        canton=c.canton,
        address=c.address,
        subscribed_capital=c.subscribed_capital,
        incorporation_date=c.incorporation_date,
        last_balance_year=c.last_balance_year,
        directory_updated_at=c.directory_updated_at,
        genesys_score=c.genesys_score,
        country=c.country or "EC",
        currency=c.currency,
        tax_status=c.tax_status,
        website=c.website,
        data_sources=c.data_sources,
        updated_at=c.updated_at,
    )


def ec_company_to_entity(row: m.EcCompanyModel) -> EcCompany:
    return EcCompany(
        id=row.id,
        ruc=row.ruc,
        name=row.name,
        expediente=row.expediente,
        company_type=row.company_type,
        province=row.province,
        province_code=row.province_code,
        ciiu_code=row.ciiu_code,
        ciiu_section=row.ciiu_section,
        activity=row.activity,
        fiscal_year=row.fiscal_year,
        revenue=row.revenue,
        total_income=row.total_income,
        assets=row.assets,
        equity=row.equity,
        net_profit=row.net_profit,
        employees=row.employees,
        phone=row.phone,
        legal_status=row.legal_status,
        legal_rep_name=row.legal_rep_name,
        legal_rep_title=row.legal_rep_title,
        legal_rep_is_company=row.legal_rep_is_company,
        city=row.city,
        canton=row.canton,
        address=row.address,
        subscribed_capital=row.subscribed_capital,
        incorporation_date=row.incorporation_date,
        last_balance_year=row.last_balance_year,
        directory_updated_at=row.directory_updated_at,
        genesys_score=row.genesys_score,
        country=row.country or "EC",
        currency=row.currency,
        tax_status=row.tax_status,
        website=row.website,
        data_sources=row.data_sources,
        updated_at=row.updated_at,
    )


# --- InterestFilter -----------------------------------------------------
def interest_filter_to_model(f: InterestFilter) -> m.InterestFilterModel:
    return m.InterestFilterModel(
        id=f.id,
        workspace_id=f.workspace_id,
        name=f.name,
        titles=list(f.titles),
        seniorities=list(f.seniorities),
        industries=list(f.industries),
        org_locations=list(f.org_locations),
        employee_ranges=list(f.employee_ranges),
        keywords=f.keywords,
        enabled=f.enabled,
        created_at=f.created_at,
        updated_at=f.updated_at,
    )


def interest_filter_to_entity(row: m.InterestFilterModel) -> InterestFilter:
    return InterestFilter(
        id=row.id,
        workspace_id=row.workspace_id,
        name=row.name,
        titles=list(row.titles or []),
        seniorities=list(row.seniorities or []),
        industries=list(row.industries or []),
        org_locations=list(row.org_locations or []),
        employee_ranges=list(row.employee_ranges or []),
        keywords=row.keywords,
        enabled=row.enabled,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _node_to_dict(node: NodeState) -> dict:
    return {
        "name": node.name,
        "status": node.status.value,
        "message": node.message,
        "started_at": _iso(node.started_at),
        "finished_at": _iso(node.finished_at),
    }


def _node_from_dict(data: dict) -> NodeState:
    return NodeState(
        name=data.get("name", ""),
        status=AgentRunStatus(data.get("status", "pending")),
        message=data.get("message", ""),
        started_at=_parse_dt(data.get("started_at")),
        finished_at=_parse_dt(data.get("finished_at")),
    )
