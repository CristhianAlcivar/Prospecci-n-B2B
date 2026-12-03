"""SQLAlchemy ORM models. Deliberately separate from domain entities;
repositories map between the two so the API never returns ORM objects.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class WorkspaceModel(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), ForeignKey("workspaces.id"))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(50), default="sales")
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SalesProfileModel(Base):
    __tablename__ = "sales_profiles"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), ForeignKey("workspaces.id"), index=True)
    profile_url: Mapped[str] = mapped_column(String(500), index=True)
    name: Mapped[str] = mapped_column(String(200))
    topic: Mapped[str] = mapped_column(String(300))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LinkedInPostModel(Base):
    __tablename__ = "linkedin_posts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    sales_profile_id: Mapped[str] = mapped_column(String(32), ForeignKey("sales_profiles.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    post_url: Mapped[str] = mapped_column(String(500))
    author_name: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    topic_relevance: Mapped[float] = mapped_column(Float, default=0.0)
    matched_topic: Mapped[bool] = mapped_column(Boolean, default=False)
    engagement_count: Mapped[int] = mapped_column(Integer, default=0)
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class EngagementModel(Base):
    __tablename__ = "engagements"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    post_id: Mapped[str] = mapped_column(String(32), ForeignKey("linkedin_posts.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    actor_name: Mapped[str] = mapped_column(String(200))
    actor_profile_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_headline: Mapped[str | None] = mapped_column(String(400), nullable=True)
    type: Mapped[str] = mapped_column(String(20))
    comment_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class LeadModel(Base):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    dedup_key: Mapped[str] = mapped_column(String(400), index=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(400), nullable=True)
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_post_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_engagement_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sales_profile_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="new", index=True)
    pipeline_stage: Mapped[str] = mapped_column(String(30), default="discovery", index=True)
    relevant: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    relevance_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    sentiment: Mapped[str | None] = mapped_column(String(20), nullable=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    # denormalized current score for fast listing
    current_score: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    score_band: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LeadEnrichmentModel(Base):
    __tablename__ = "lead_enrichments"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    lead_id: Mapped[str] = mapped_column(String(32), ForeignKey("leads.id"), unique=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    company_domain: Mapped[str | None] = mapped_column(String(200), nullable=True)
    company_size: Mapped[str | None] = mapped_column(String(50), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True)
    seniority: Mapped[str | None] = mapped_column(String(80), nullable=True)
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source: Mapped[str] = mapped_column(String(50), default="mock")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    raw: Mapped[dict] = mapped_column(JSON, default=dict)


class LeadScoreModel(Base):
    __tablename__ = "lead_scores"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    lead_id: Mapped[str] = mapped_column(String(32), ForeignKey("leads.id"), index=True)
    value: Mapped[int] = mapped_column(Integer)
    band: Mapped[str] = mapped_column(String(10))
    breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    rationale: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(60), default="rule-based-v1")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ConversationModel(Base):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    lead_id: Mapped[str] = mapped_column(String(32), ForeignKey("leads.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    channel: Mapped[str] = mapped_column(String(20), default="linkedin")
    summary: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_interaction_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ConversationMessageModel(Base):
    __tablename__ = "conversation_messages"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(32), ForeignKey("conversations.id"), index=True)
    direction: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    author: Mapped[str] = mapped_column(String(80), default="system")
    draft_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MessageDraftModel(Base):
    __tablename__ = "message_drafts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    lead_id: Mapped[str] = mapped_column(String(32), ForeignKey("leads.id"), index=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="suggested", index=True)
    content: Mapped[str] = mapped_column(Text)
    rationale: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(80), default="OutreachAgent")
    variant: Mapped[str | None] = mapped_column(String(40), nullable=True)
    conversation_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class KnowledgeDocumentModel(Base):
    __tablename__ = "knowledge_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    doc_type: Mapped[str] = mapped_column(String(30), default="other")
    source: Mapped[str | None] = mapped_column(String(400), nullable=True)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    doc_metadata: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TargetCompanyModel(Base):
    __tablename__ = "target_companies"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    domain: Mapped[str] = mapped_column(String(255), index=True)
    name: Mapped[str] = mapped_column(String(300))
    industry: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    size: Mapped[str | None] = mapped_column(String(50), nullable=True)
    technologies: Mapped[list] = mapped_column(JSON, default=list)
    tech_category: Mapped[str] = mapped_column(String(20), default="unknown", index=True)
    tech_verdict: Mapped[str] = mapped_column(Text, default="")
    key_contacts: Mapped[list] = mapped_column(JSON, default=list)
    qualification_score: Mapped[int] = mapped_column(Integer, default=0, index=True)
    status: Mapped[str] = mapped_column(String(30), default="review", index=True)
    source_filter: Mapped[str | None] = mapped_column(String(120), nullable=True)
    research_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    fit_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_approach: Mapped[str | None] = mapped_column(Text, nullable=True)
    fit_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    researched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    research_evidence: Mapped[list] = mapped_column(JSON, default=list)
    evidence_collected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    employee_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    annual_revenue: Mapped[str | None] = mapped_column(String(120), nullable=True)
    founded_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    firmographics: Mapped[dict] = mapped_column(JSON, default=dict)
    enriched_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    enrichment_source: Mapped[str | None] = mapped_column(String(30), nullable=True)
    pain_hypothesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_hypothesis: Mapped[str | None] = mapped_column(Text, nullable=True)
    discovery_questions: Mapped[list] = mapped_column(JSON, default=list)
    brief_generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    outreach: Mapped[dict] = mapped_column(JSON, default=dict)
    outreach_generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    buy_signals: Mapped[list] = mapped_column(JSON, default=list)
    signal_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    signals_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    signals_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_band: Mapped[str | None] = mapped_column(String(4), nullable=True)
    prepared_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Indexed: every prospecting query filters "not contacted yet" on it.
    contacted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    contact_channel: Mapped[str | None] = mapped_column(String(30), nullable=True)
    contact_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Commercial process. NULL = never moved explicitly: derived on read.
    sales_stage: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    stage_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    lost_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Cliente actual (NULL = prospect). Indexed: every search excludes them.
    client_since: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    discovered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SalesProjectModel(Base):
    __tablename__ = "sales_projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    company_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("target_companies.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="oportunidad", index=True)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    expected_close_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    owner: Mapped[str | None] = mapped_column(String(200), nullable=True)
    probability: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SalesTargetModel(Base):
    """Monthly sales goal of a seller (``owner`` = the name projects carry)."""

    __tablename__ = "sales_targets"
    __table_args__ = (
        UniqueConstraint("workspace_id", "owner", "year", "month", name="uq_sales_target"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    owner: Mapped[str] = mapped_column(String(200))
    year: Mapped[int] = mapped_column(Integer, index=True)
    month: Mapped[int] = mapped_column(Integer)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    updated_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SalesActivityModel(Base):
    __tablename__ = "sales_activities"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    company_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("target_companies.id"), index=True
    )
    project_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("sales_projects.id"), nullable=True, index=True
    )
    type: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)
    contact_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SalesTaskModel(Base):
    __tablename__ = "sales_tasks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    company_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("target_companies.id"), index=True
    )
    project_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("sales_projects.id"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(300))
    due_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default="pendiente", index=True)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CompanyPersonModel(Base):
    __tablename__ = "company_people"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    company_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("target_companies.id"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    seniority: Mapped[str | None] = mapped_column(String(80), nullable=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(50), nullable=True)
    linkedin_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    headline: Mapped[str | None] = mapped_column(String(400), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    source: Mapped[str] = mapped_column(String(30), default="mock")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EcCompanyModel(Base):
    """Ecuador's company registry from SuperCías open data (shared catalogue,
    not workspace-scoped). Refreshed by scripts/ingest_supercias.py."""

    __tablename__ = "ec_companies"
    # Identidad multipaís (country, ruc). El único actual sobre ``ruc`` se
    # conserva: los RUC de EC (13 dígitos) y PE (11) no colisionan.
    __table_args__ = (
        Index("uq_ec_companies_country_ruc", "country", "ruc", unique=True),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    ruc: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    country: Mapped[str] = mapped_column(
        String(2), index=True, default="EC", server_default="EC"
    )
    # Moneda original de los importes (revenue, assets…); nunca se convierte.
    currency: Mapped[str | None] = mapped_column(
        String(3), nullable=True, default="USD", server_default="USD"
    )
    # Situación TRIBUTARIA (SRI/SUNAT); distinta de legal_status (societaria).
    tax_status: Mapped[str | None] = mapped_column(String(80), nullable=True)
    website: Mapped[str | None] = mapped_column(String(300), nullable=True)
    # Procedencia de los datos: {"supercias": {...}, ...}
    data_sources: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    name: Mapped[str] = mapped_column(String(500), index=True)
    expediente: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    company_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    province: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    province_code: Mapped[str | None] = mapped_column(String(10), nullable=True)
    ciiu_code: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    ciiu_section: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    # CIIU descriptions run long (some > 400 chars) → unbounded Text.
    activity: Mapped[str | None] = mapped_column(Text, nullable=True)
    fiscal_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    revenue: Mapped[float | None] = mapped_column(Float, nullable=True, index=True)
    total_income: Mapped[float | None] = mapped_column(Float, nullable=True)
    assets: Mapped[float | None] = mapped_column(Float, nullable=True)
    equity: Mapped[float | None] = mapped_column(Float, nullable=True)
    net_profit: Mapped[float | None] = mapped_column(Float, nullable=True)
    employees: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # --- SuperCías directory columns (directorio_companias.xlsx) ---------
    # E.164-normalised when possible; the raw file has local numbers ("02…").
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # SITUACIÓN LEGAL — indexed because ~19% of the registry is dissolved or
    # in liquidation and searches must be able to exclude the dead ones.
    legal_status: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    legal_rep_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    legal_rep_title: Mapped[str | None] = mapped_column(String(150), nullable=True)
    # ~0.8% of REPRESENTANTE values are companies (S.A./CIA/LTDA…), not
    # people; flagging them keeps outreach from "emailing" a holding.
    legal_rep_is_company: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    canton: Mapped[str | None] = mapped_column(String(120), nullable=True)
    # CALLE + NÚMERO + INTERSECCIÓN + BARRIO concatenated by the ingest.
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    subscribed_capital: Mapped[float | None] = mapped_column(Float, nullable=True)
    incorporation_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_balance_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # "FECHA DE ACTUALIZACION" from the directory file's preamble, so we can
    # tell how fresh the contact data is without re-downloading the XLSX.
    directory_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Precomputed Genesys-fit score (0-100). Indexed so ORDER BY genesys_score
    # can surface high-fit companies that a top-N-by-revenue cut would drop;
    # NULL means "not yet computed" and the serializer falls back to the pure
    # score_genesys_fit() calculation.
    genesys_score: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EcCompanyScoreModel(Base):
    """Puntuación precalculada de una empresa del catálogo para un producto.

    Existe para filtrar, ordenar y agregar por producto EN SQL sobre todo el
    universo (cientos de miles de filas). La explicación completa
    (factors, available, missing…) NO se guarda: se calcula en vivo con el
    mismo motor al abrir el detalle. Se recalcula con scripts/score_products.py.
    """

    __tablename__ = "ec_company_scores"
    __table_args__ = (
        Index("ix_ec_company_scores_product_priority", "product_key", "priority"),
        Index("ix_ec_company_scores_product_tier", "product_key", "tier"),
    )

    country: Mapped[str] = mapped_column(String(2), primary_key=True)
    ruc: Mapped[str] = mapped_column(String(20), primary_key=True)
    product_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    affinity: Mapped[int] = mapped_column(Integer)
    economic_capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    contactability: Mapped[int] = mapped_column(Integer)
    data_quality: Mapped[int] = mapped_column(Integer)
    priority: Mapped[int] = mapped_column(Integer)
    tier: Mapped[str] = mapped_column(String(5))
    confidence: Mapped[str] = mapped_column(String(5))
    model_version: Mapped[str] = mapped_column(String(60))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InterestFilterModel(Base):
    __tablename__ = "interest_filters"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    name: Mapped[str] = mapped_column(String(200), default="Filtro de interés")
    titles: Mapped[list] = mapped_column(JSON, default=list)
    seniorities: Mapped[list] = mapped_column(JSON, default=list)
    industries: Mapped[list] = mapped_column(JSON, default=list)
    org_locations: Mapped[list] = mapped_column(JSON, default=list)
    employee_ranges: Mapped[list] = mapped_column(JSON, default=list)
    keywords: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AgentRunModel(Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    workflow: Mapped[str] = mapped_column(String(80), default="ProspectingGraph")
    trigger: Mapped[str] = mapped_column(String(40), default="manual")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    nodes: Mapped[list] = mapped_column(JSON, default=list)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SearchConversationModel(Base):
    """Thread of the conversational company search (chat de empresas)."""

    __tablename__ = "search_conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(32), index=True)
    created_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SearchChatMessageModel(Base):
    __tablename__ = "search_chat_messages"
    # The DB itself guarantees the dialogue sequence has no duplicate
    # positions: one (conversation, seq) pair per message.
    __table_args__ = (
        UniqueConstraint("conversation_id", "seq", name="uq_search_chat_seq"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("search_conversations.id"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(12))
    content: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class IntegrationSettingModel(Base):
    """Valor de una integración guardado desde la vista de Configuración.

    Global (no por workspace): son las claves del sistema. Los secretos se
    guardan cifrados (``SecretBox``); el resto, en texto."""

    __tablename__ = "integration_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
